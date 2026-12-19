const express = require('express');
const { Pool } = require('pg');
const { createClient } = require('redis');
const client = require('prom-client');

const SERVICE_NAME = 'order-service';
const PORT = parseInt(process.env.PORT || '3002', 10);
const INVENTORY_SERVICE_URL = process.env.INVENTORY_SERVICE_URL || 'http://localhost:8001';

function log(level, message, meta = {}) {
  console.log(JSON.stringify({
    timestamp: new Date().toISOString(),
    level,
    service: SERVICE_NAME,
    message,
    ...meta,
  }));
}

const register = new client.Registry();
client.collectDefaultMetrics({ register, prefix: 'kubesentinel_order_' });

const httpRequestsTotal = new client.Counter({
  name: 'http_requests_total',
  help: 'Total HTTP requests',
  labelNames: ['service', 'method', 'route', 'status'],
  registers: [register],
});

const httpRequestDuration = new client.Histogram({
  name: 'http_request_duration_seconds',
  help: 'HTTP request latency in seconds',
  labelNames: ['service', 'method', 'route', 'status'],
  buckets: [0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5],
  registers: [register],
});

const ordersProcessedTotal = new client.Counter({
  name: 'orders_processed_total',
  help: 'Orders processed by status',
  labelNames: ['status'],
  registers: [register],
});

const pool = new Pool({
  host: process.env.POSTGRES_HOST || 'localhost',
  port: parseInt(process.env.POSTGRES_PORT || '5432', 10),
  database: process.env.POSTGRES_DB || 'kubesentinel',
  user: process.env.POSTGRES_USER || 'kubesentinel',
  password: process.env.POSTGRES_PASSWORD || 'kubesentinel_dev_pass',
  max: 15,
  idleTimeoutMillis: 30000,
  connectionTimeoutMillis: 5000,
});

const redisClient = createClient({
  url: process.env.REDIS_URL || `redis://${process.env.REDIS_HOST || 'localhost'}:${process.env.REDIS_PORT || '6379'}`,
});
redisClient.on('error', (err) => log('warn', 'Redis error', { error: err.message }));

let redisReady = false;
let chaosState = {
  injectedLatencyMs: 0,
  errorRatePercent: 0,
};

async function initDependencies() {
  try {
    await pool.query(`
      CREATE TABLE IF NOT EXISTS orders (
        id SERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL,
        sku VARCHAR(64) NOT NULL,
        quantity INTEGER NOT NULL,
        total_amount NUMERIC(10, 2) NOT NULL,
        status VARCHAR(32) NOT NULL DEFAULT 'confirmed',
        created_at TIMESTAMPTZ DEFAULT NOW()
      );
    `);
    log('info', 'Orders schema initialized');
  } catch (err) {
    log('error', 'PostgreSQL init failed', { error: err.message });
  }

  try {
    if (!redisClient.isOpen) {
      await redisClient.connect();
    }
    redisReady = true;
    log('info', 'Redis connected');
  } catch (err) {
    redisReady = false;
    log('warn', 'Redis unavailable', { error: err.message });
  }
}

const app = express();
app.use(express.json());

// Chaos injection middleware for live SRE demos
app.use(async (req, res, next) => {
  if (req.path.startsWith('/api/chaos') || req.path === '/healthz' || req.path === '/metrics') {
    return next();
  }
  if (chaosState.injectedLatencyMs > 0) {
    await new Promise((r) => setTimeout(r, chaosState.injectedLatencyMs));
  }
  if (chaosState.errorRatePercent > 0 && Math.random() * 100 < chaosState.errorRatePercent) {
    log('error', 'Simulated upstream failure in order-service', { path: req.path });
    return res.status(503).json({ error: 'Injected 503 failure for SRE simulation' });
  }
  next();
});

app.use((req, res, next) => {
  const start = process.hrtime.bigint();
  res.on('finish', () => {
    const durationSec = Number(process.hrtime.bigint() - start) / 1e9;
    const route = req.route ? req.route.path : req.path;
    const labels = {
      service: SERVICE_NAME,
      method: req.method,
      route,
      status: String(res.statusCode),
    };
    httpRequestsTotal.inc(labels);
    httpRequestDuration.observe(labels, durationSec);
  });
  next();
});

app.get('/healthz', (req, res) => {
  res.json({ status: 'ok', service: SERVICE_NAME, chaos: chaosState });
});

app.get('/readyz', async (req, res) => {
  try {
    await pool.query('SELECT 1');
    res.json({ status: 'ready', postgres: true, redis: redisReady });
  } catch (err) {
    res.status(503).json({ status: 'not_ready', postgres: false, error: err.message });
  }
});

app.get('/metrics', async (req, res) => {
  res.set('Content-Type', register.contentType);
  res.end(await register.metrics());
});

app.post('/api/orders', async (req, res) => {
  const { userId = 1, sku, quantity = 1 } = req.body || {};
  if (!sku || quantity <= 0) {
    return res.status(400).json({ error: 'Valid sku and positive quantity required' });
  }

  try {
    // Call inventory-service to reserve stock
    const invResponse = await fetch(`${INVENTORY_SERVICE_URL}/api/inventory/${encodeURIComponent(sku)}/reserve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ quantity }),
      signal: AbortSignal.timeout(5000),
    });

    if (!invResponse.ok) {
      const errBody = await invResponse.text();
      ordersProcessedTotal.inc({ status: 'rejected' });
      log('warn', 'Inventory reservation failed', { sku, status: invResponse.status, errBody });
      return res.status(invResponse.status).json({ error: 'Inventory reservation failed', details: errBody });
    }

    const invData = await invResponse.json();
    const totalAmount = Number((invData.unit_price * quantity).toFixed(2));

    const result = await pool.query(
      'INSERT INTO orders (user_id, sku, quantity, total_amount, status) VALUES ($1, $2, $3, $4, $5) RETURNING *',
      [userId, sku, quantity, totalAmount, 'confirmed']
    );
    const order = result.rows[0];
    ordersProcessedTotal.inc({ status: 'confirmed' });

    if (redisReady) {
      await redisClient.del('orders:recent');
    }

    log('info', 'Order created', { orderId: order.id, sku, quantity, totalAmount });
    return res.status(201).json({ order });
  } catch (err) {
    ordersProcessedTotal.inc({ status: 'failed' });
    log('error', 'Order creation failed', { error: err.message, sku });
    return res.status(502).json({ error: 'Order processing failed', details: err.message });
  }
});

app.get('/api/orders', async (req, res) => {
  try {
    if (redisReady) {
      const cached = await redisClient.get('orders:recent');
      if (cached) {
        return res.json({ source: 'redis_cache', orders: JSON.parse(cached) });
      }
    }
    const result = await pool.query('SELECT * FROM orders ORDER BY created_at DESC LIMIT 50');
    if (redisReady) {
      await redisClient.set('orders:recent', JSON.stringify(result.rows), { EX: 15 });
    }
    return res.json({ source: 'postgres', orders: result.rows });
  } catch (err) {
    log('error', 'Error fetching orders', { error: err.message });
    return res.status(500).json({ error: 'Failed to load orders' });
  }
});

// Chaos endpoints for SRE live demonstrations
app.post('/api/chaos/configure', (req, res) => {
  const { injectedLatencyMs = 0, errorRatePercent = 0 } = req.body || {};
  chaosState = {
    injectedLatencyMs: Math.max(0, Math.min(10000, Number(injectedLatencyMs))),
    errorRatePercent: Math.max(0, Math.min(100, Number(errorRatePercent))),
  };
  log('warn', 'Chaos configuration updated', chaosState);
  res.json({ status: 'updated', chaos: chaosState });
});

app.post('/api/chaos/reset', (req, res) => {
  chaosState = { injectedLatencyMs: 0, errorRatePercent: 0 };
  log('info', 'Chaos configuration reset');
  res.json({ status: 'reset', chaos: chaosState });
});

if (require.main === module) {
  initDependencies().finally(() => {
    app.listen(PORT, () => {
      log('info', `${SERVICE_NAME} listening on port ${PORT}`);
    });
  });
}

module.exports = { app };
