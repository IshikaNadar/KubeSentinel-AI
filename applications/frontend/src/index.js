const express = require('express');
const path = require('path');
const client = require('prom-client');

const SERVICE_NAME = 'frontend';
const PORT = parseInt(process.env.PORT || '3000', 10);
const USER_SERVICE_URL = process.env.USER_SERVICE_URL || 'http://localhost:3001';
const ORDER_SERVICE_URL = process.env.ORDER_SERVICE_URL || 'http://localhost:3002';
const INVENTORY_SERVICE_URL = process.env.INVENTORY_SERVICE_URL || 'http://localhost:8001';
const AI_AGENT_URL = process.env.AI_AGENT_URL || 'http://localhost:8000';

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
client.collectDefaultMetrics({ register, prefix: 'kubesentinel_frontend_' });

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
  buckets: [0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5],
  registers: [register],
});

async function fetchJsonSafe(url, options = {}, fallback = null) {
  try {
    const res = await fetch(url, {
      ...options,
      signal: AbortSignal.timeout(4000),
    });
    if (!res.ok) {
      return fallback;
    }
    return await res.json();
  } catch (err) {
    return fallback;
  }
}

const app = express();
app.set('view engine', 'ejs');
app.set('views', path.join(__dirname, '..', 'views'));
app.use(express.json());
app.use(express.urlencoded({ extended: true }));
app.use('/public', express.static(path.join(__dirname, '..', 'public')));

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
  res.json({ status: 'ok', service: SERVICE_NAME });
});

app.get('/readyz', (req, res) => {
  res.json({ status: 'ready', service: SERVICE_NAME });
});

app.get('/metrics', async (req, res) => {
  res.set('Content-Type', register.contentType);
  res.end(await register.metrics());
});

// 1. AI SRE Control Plane & Incident War Room
app.get('/', async (req, res) => {
  const [agentSummary, incidentsData, topologyData] = await Promise.all([
    fetchJsonSafe(`${AI_AGENT_URL}/api/dashboard/summary`, {}, {
      default_namespace: 'dev',
      storage_mode: 'offline',
      mttd_seconds: null,
      mttr_seconds: null,
      avg_confidence: null,
      total_incidents: 0,
      pending_approvals: 0,
      resolved_incidents: 0,
      agent_mode: 'offline',
    }),
    fetchJsonSafe(`${AI_AGENT_URL}/api/incidents`, {}, { incidents: [] }),
    fetchJsonSafe(`${AI_AGENT_URL}/api/topology`, {}, { nodes: [], edges: [] }),
  ]);

  res.render('dashboard', {
    page: 'dashboard',
    summary: agentSummary,
    incidents: incidentsData.incidents || [],
    topology: topologyData,
    grafanaUrl: process.env.GRAFANA_PUBLIC_URL || 'http://localhost:3030',
  });
});

// 2. E-Commerce Storefront Workload
app.get('/shop', async (req, res) => {
  const [invData, ordersData] = await Promise.all([
    fetchJsonSafe(`${INVENTORY_SERVICE_URL}/api/inventory`, {}, { items: [], source: 'unavailable' }),
    fetchJsonSafe(`${ORDER_SERVICE_URL}/api/orders`, {}, { orders: [], source: 'unavailable' }),
  ]);

  res.render('shop', {
    page: 'shop',
    inventory: invData.items || [],
    orders: ordersData.orders || [],
    inventorySource: invData.source || 'offline',
  });
});

// 3. AI FinOps Cost Intelligence
app.get('/finops', async (req, res) => {
  const finopsData = await fetchJsonSafe(`${AI_AGENT_URL}/api/finops/report`, {}, {
    namespace: 'dev',
    budget_inr: 28000,
    actual_spend_inr: null,
    billing_status: 'unavailable',
    billing_detail: 'AI agent unreachable',
    prometheus_utilization_available: false,
    deployments_analyzed: 0,
    recommendations: [],
    allocations: [],
    allocations_are_estimates: true,
  });

  res.render('finops', {
    page: 'finops',
    finops: finopsData,
  });
});

// 4. Audit Logs, GitOps & Terraform Drift
app.get('/audit', async (req, res) => {
  const [auditData, driftData] = await Promise.all([
    fetchJsonSafe(`${AI_AGENT_URL}/api/audit-logs`, {}, { logs: [] }),
    fetchJsonSafe(`${AI_AGENT_URL}/api/terraform/drift`, {}, { status: 'NOT_CHECKED', detail: 'AI agent unreachable', resources: [] }),
  ]);

  res.render('audit', {
    page: 'audit',
    logs: auditData.logs || [],
    drift: driftData,
  });
});

// Proxy APIs for interactive UI actions
app.post('/api/proxy/orders', async (req, res) => {
  try {
    const upstream = await fetch(`${ORDER_SERVICE_URL}/api/orders`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req.body),
    });
    const data = await upstream.json();
    res.status(upstream.status).json(data);
  } catch (err) {
    res.status(502).json({ error: 'Order service unreachable', details: err.message });
  }
});

app.post('/api/proxy/agent/simulate-incident', async (req, res) => {
  try {
    const upstream = await fetch(`${AI_AGENT_URL}/api/incidents/simulate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req.body),
    });
    const data = await upstream.json();
    res.status(upstream.status).json(data);
  } catch (err) {
    res.status(502).json({ error: 'AI agent unreachable', details: err.message });
  }
});

app.post('/api/proxy/agent/incidents/:id/approve', async (req, res) => {
  try {
    const upstream = await fetch(`${AI_AGENT_URL}/api/incidents/${encodeURIComponent(req.params.id)}/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req.body || {}),
    });
    const data = await upstream.json();
    res.status(upstream.status).json(data);
  } catch (err) {
    res.status(502).json({ error: 'AI agent unreachable', details: err.message });
  }
});

app.post('/api/proxy/agent/incidents/:id/reject', async (req, res) => {
  try {
    const upstream = await fetch(`${AI_AGENT_URL}/api/incidents/${encodeURIComponent(req.params.id)}/reject`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req.body || {}),
    });
    const data = await upstream.json();
    res.status(upstream.status).json(data);
  } catch (err) {
    res.status(502).json({ error: 'AI agent unreachable', details: err.message });
  }
});

app.post('/api/proxy/chaos/:service/:action', async (req, res) => {
  const { service, action } = req.params;
  let targetBase = INVENTORY_SERVICE_URL;
  if (service === 'order-service') targetBase = ORDER_SERVICE_URL;
  try {
    const upstream = await fetch(`${targetBase}/api/chaos/${encodeURIComponent(action)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req.body || {}),
    });
    const data = await upstream.json();
    res.status(upstream.status).json(data);
  } catch (err) {
    res.status(502).json({ error: `Chaos call to ${service} failed`, details: err.message });
  }
});

if (require.main === module) {
  app.listen(PORT, () => {
    log('info', `${SERVICE_NAME} listening on port ${PORT}`);
  });
}

module.exports = { app };
