const express = require('express');
const bcrypt = require('bcryptjs');
const jwt = require('jsonwebtoken');
const { Pool } = require('pg');
const { createClient } = require('redis');
const client = require('prom-client');

const SERVICE_NAME = 'user-service';
const PORT = parseInt(process.env.PORT || '3001', 10);
const JWT_SECRET = process.env.JWT_SECRET || 'kubesentinel_local_jwt_secret';

function log(level, message, meta = {}) {
  console.log(JSON.stringify({
    timestamp: new Date().toISOString(),
    level,
    service: SERVICE_NAME,
    message,
    ...meta,
  }));
}

// Prometheus registry and metrics
const register = new client.Registry();
client.collectDefaultMetrics({ register, prefix: 'kubesentinel_user_' });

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

// Database & Redis connections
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
redisClient.on('error', (err) => log('warn', 'Redis connection error', { error: err.message }));

let dbReady = false;
let redisReady = false;

async function initDependencies() {
  try {
    await pool.query(`
      CREATE TABLE IF NOT EXISTS users (
        id SERIAL PRIMARY KEY,
        email VARCHAR(255) UNIQUE NOT NULL,
        name VARCHAR(255) NOT NULL,
        password_hash VARCHAR(255) NOT NULL,
        role VARCHAR(50) DEFAULT 'customer',
        created_at TIMESTAMPTZ DEFAULT NOW()
      );
    `);
    // Seed a demo SRE user and customer
    const demoHash = await bcrypt.hash('SentinelDemo@2026', 8);
    await pool.query(
      `INSERT INTO users (email, name, password_hash, role)
       VALUES ($1, $2, $3, $4), ($5, $6, $7, $8)
       ON CONFLICT (email) DO NOTHING`,
      [
        'sre@kubesentinel.ai', 'Platform SRE Lead', demoHash, 'sre_admin',
        'customer@kubesentinel.ai', 'Demo Shopper', demoHash, 'customer',
      ]
    );
    dbReady = true;
    log('info', 'PostgreSQL schema initialized');
  } catch (err) {
    dbReady = false;
    log('error', 'PostgreSQL initialization failed', { error: err.message });
  }

  try {
    if (!redisClient.isOpen) {
      await redisClient.connect();
    }
    redisReady = true;
    log('info', 'Redis connected');
  } catch (err) {
    redisReady = false;
    log('warn', 'Redis unavailable, continuing without cache', { error: err.message });
  }
}

const app = express();
app.use(express.json());

// Request instrumentation middleware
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
    if (req.path !== '/metrics' && req.path !== '/healthz') {
      log('info', 'HTTP request completed', {
        method: req.method,
        path: req.path,
        status: res.statusCode,
        durationMs: Math.round(durationSec * 1000),
      });
    }
  });
  next();
});

// Liveness & Readiness probes
app.get('/healthz', (req, res) => {
  res.json({ status: 'ok', service: SERVICE_NAME, uptime: process.uptime() });
});

app.get('/readyz', async (req, res) => {
  try {
    await pool.query('SELECT 1');
    dbReady = true;
    res.json({ status: 'ready', postgres: true, redis: redisReady });
  } catch (err) {
    dbReady = false;
    res.status(503).json({ status: 'not_ready', postgres: false, error: err.message });
  }
});

app.get('/metrics', async (req, res) => {
  res.set('Content-Type', register.contentType);
  res.end(await register.metrics());
});

// Auth & User Endpoints
app.post('/api/users/register', async (req, res) => {
  const { email, name, password } = req.body || {};
  if (!email || !name || !password) {
    return res.status(400).json({ error: 'email, name, and password are required' });
  }
  try {
    const passwordHash = await bcrypt.hash(password, 10);
    const result = await pool.query(
      'INSERT INTO users (email, name, password_hash) VALUES ($1, $2, $3) RETURNING id, email, name, role, created_at',
      [email.toLowerCase(), name, passwordHash]
    );
    const user = result.rows[0];
    log('info', 'User registered', { userId: user.id, email: user.email });
    return res.status(201).json({ user });
  } catch (err) {
    if (err.code === '23505') {
      return res.status(409).json({ error: 'Email already registered' });
    }
    log('error', 'Failed to register user', { error: err.message });
    return res.status(500).json({ error: 'Internal server error' });
  }
});

app.post('/api/users/login', async (req, res) => {
  const { email, password } = req.body || {};
  if (!email || !password) {
    return res.status(400).json({ error: 'email and password are required' });
  }
  try {
    const result = await pool.query(
      'SELECT id, email, name, password_hash, role FROM users WHERE email = $1',
      [email.toLowerCase()]
    );
    if (result.rows.length === 0) {
      return res.status(401).json({ error: 'Invalid credentials' });
    }
    const user = result.rows[0];
    const valid = await bcrypt.compare(password, user.password_hash);
    if (!valid) {
      return res.status(401).json({ error: 'Invalid credentials' });
    }
    const token = jwt.sign(
      { sub: user.id, email: user.email, role: user.role },
      JWT_SECRET,
      { expiresIn: '12h' }
    );
    if (redisReady) {
      await redisClient.set(`user:session:${user.id}`, JSON.stringify({ id: user.id, email: user.email, role: user.role }), { EX: 3600 });
    }
    return res.json({
      token,
      user: { id: user.id, email: user.email, name: user.name, role: user.role },
    });
  } catch (err) {
    log('error', 'Login error', { error: err.message });
    return res.status(500).json({ error: 'Internal server error' });
  }
});

app.get('/api/users', async (req, res) => {
  try {
    if (redisReady) {
      const cached = await redisClient.get('users:list');
      if (cached) {
        return res.json({ source: 'redis_cache', users: JSON.parse(cached) });
      }
    }
    const result = await pool.query('SELECT id, email, name, role, created_at FROM users ORDER BY id ASC LIMIT 50');
    if (redisReady) {
      await redisClient.set('users:list', JSON.stringify(result.rows), { EX: 30 });
    }
    return res.json({ source: 'postgres', users: result.rows });
  } catch (err) {
    log('error', 'Error fetching users', { error: err.message });
    return res.status(500).json({ error: 'Failed to load users' });
  }
});

app.get('/api/users/:id', async (req, res) => {
  const userId = parseInt(req.params.id, 10);
  if (Number.isNaN(userId)) {
    return res.status(400).json({ error: 'Invalid user id' });
  }
  try {
    const result = await pool.query('SELECT id, email, name, role, created_at FROM users WHERE id = $1', [userId]);
    if (result.rows.length === 0) {
      return res.status(404).json({ error: 'User not found' });
    }
    return res.json({ user: result.rows[0] });
  } catch (err) {
    log('error', 'Error fetching user', { error: err.message, userId });
    return res.status(500).json({ error: 'Internal server error' });
  }
});

if (require.main === module) {
  initDependencies().finally(() => {
    app.listen(PORT, () => {
      log('info', `${SERVICE_NAME} listening on port ${PORT}`);
    });
  });
}

module.exports = { app };
