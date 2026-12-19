const test = require('node:test');
const assert = require('node:assert/strict');
const { app } = require('../src/index');

test('GET /healthz returns ok status', async () => {
  const server = app.listen(0);
  const { port } = server.address();
  try {
    const res = await fetch(`http://127.0.0.1:${port}/healthz`);
    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(body.status, 'ok');
    assert.equal(body.service, 'order-service');
  } finally {
    server.close();
  }
});
