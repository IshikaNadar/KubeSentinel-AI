import json
import logging
import math
import os
import signal
import sys
import threading
import time
from contextlib import asynccontextmanager
from typing import Optional

import psycopg2
from psycopg2.extras import RealDictCursor
import redis
from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel

SERVICE_NAME = "inventory-service"


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "level": record.levelname.lower(),
            "service": SERVICE_NAME,
            "message": record.getMessage(),
        }
        if hasattr(record, "extra_fields"):
            payload.update(record.extra_fields)
        return json.dumps(payload)


logger = logging.getLogger(SERVICE_NAME)
logger.setLevel(logging.INFO)
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(JsonFormatter())
logger.handlers = [handler]

# Prometheus Metrics
HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["service", "method", "route", "status"],
)
HTTP_REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["service", "method", "route", "status"],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0],
)
INVENTORY_STOCK_LEVEL = Gauge(
    "inventory_stock_level",
    "Current stock level per SKU",
    ["sku"],
)
CHAOS_ACTIVE = Gauge(
    "inventory_chaos_active",
    "Whether fault injection is active",
    ["mode"],
)

# Runtime state
chaos_config = {
    "latency_ms": 0,
    "force_500": False,
    "memory_blocks": [],
}


def get_pg_conn():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "kubesentinel"),
        user=os.getenv("POSTGRES_USER", "kubesentinel"),
        password=os.getenv("POSTGRES_PASSWORD", "kubesentinel_dev_pass"),
        connect_timeout=4,
    )


def get_redis_client() -> Optional[redis.Redis]:
    url = os.getenv("REDIS_URL") or f"redis://{os.getenv('REDIS_HOST', 'localhost')}:{os.getenv('REDIS_PORT', '6379')}"
    try:
        client = redis.from_url(url, decode_responses=True, socket_timeout=2)
        client.ping()
        return client
    except Exception:
        return None


def init_db():
    try:
        with get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS inventory (
                        sku VARCHAR(64) PRIMARY KEY,
                        name VARCHAR(255) NOT NULL,
                        category VARCHAR(100) NOT NULL,
                        stock INTEGER NOT NULL,
                        unit_price NUMERIC(10, 2) NOT NULL,
                        updated_at TIMESTAMPTZ DEFAULT NOW()
                    );
                    """
                )
                seed_items = [
                    ("KUBE-NODE-X1", "Cloud Compute Node X1", "Infrastructure", 120, 149.00),
                    ("SENTINEL-MESH-PRO", "Service Mesh Telemetry License", "Observability", 85, 79.50),
                    ("ARGOCD-SYNC-PACK", "GitOps Enterprise Pipeline Pack", "Platform", 200, 45.00),
                    ("FINOPS-AUDIT-KEY", "Cloud FinOps Optimizer Key", "FinOps", 60, 199.00),
                    ("GKE-AUTOSCALE-POD", "High-Availability Pod Quota", "Compute", 350, 29.00),
                ]
                for item in seed_items:
                    cur.execute(
                        """
                        INSERT INTO inventory (sku, name, category, stock, unit_price)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (sku) DO NOTHING;
                        """,
                        item,
                    )
                    INVENTORY_STOCK_LEVEL.labels(sku=item[0]).set(item[3])
            conn.commit()
        logger.info("PostgreSQL inventory schema initialized")
    except Exception as exc:
        logger.error("Failed to initialize PostgreSQL inventory", extra={"extra_fields": {"error": str(exc)}})


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="KubeSentinel Inventory Service", version="1.2.0", lifespan=lifespan)


class ReserveRequest(BaseModel):
    quantity: int = 1


class ChaosLatencyRequest(BaseModel):
    latency_ms: int = 1500
    force_500: bool = False


@app.middleware("http")
async def instrument_and_chaos(request: Request, call_next):
    start = time.perf_counter()
    path = request.url.path
    if not path.startswith("/api/chaos") and path not in ("/healthz", "/metrics"):
        if chaos_config["latency_ms"] > 0:
            time.sleep(chaos_config["latency_ms"] / 1000.0)
        if chaos_config["force_500"]:
            HTTP_REQUESTS_TOTAL.labels(service=SERVICE_NAME, method=request.method, route=path, status="500").inc()
            logger.error("Simulated 500 error in inventory-service", extra={"extra_fields": {"path": path}})
            return Response(content=json.dumps({"error": "Simulated inventory failure"}), status_code=500, media_type="application/json")

    response = await call_next(request)
    duration = time.perf_counter() - start
    HTTP_REQUESTS_TOTAL.labels(service=SERVICE_NAME, method=request.method, route=path, status=str(response.status_code)).inc()
    HTTP_REQUEST_DURATION.labels(service=SERVICE_NAME, method=request.method, route=path, status=str(response.status_code)).observe(duration)
    return response


@app.get("/healthz")
def healthz():
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/readyz")
def readyz():
    try:
        with get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        return {"status": "ready", "postgres": True}
    except Exception as exc:
        raise HTTPException(status_code=503, detail={"status": "not_ready", "error": str(exc)})


@app.get("/metrics")
def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/inventory")
def list_inventory():
    r = get_redis_client()
    if r:
        cached = r.get("inventory:all")
        if cached:
            return {"source": "redis_cache", "items": json.loads(cached)}
    try:
        with get_pg_conn() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT sku, name, category, stock, unit_price::float FROM inventory ORDER BY sku")
                rows = cur.fetchall()
        for row in rows:
            INVENTORY_STOCK_LEVEL.labels(sku=row["sku"]).set(row["stock"])
        if r:
            r.set("inventory:all", json.dumps(rows), ex=20)
        return {"source": "postgres", "items": rows}
    except Exception as exc:
        logger.error("Failed to fetch inventory", extra={"extra_fields": {"error": str(exc)}})
        raise HTTPException(status_code=500, detail="Database error fetching inventory")


@app.post("/api/inventory/{sku}/reserve")
def reserve_inventory(sku: str, body: ReserveRequest):
    if body.quantity <= 0:
        raise HTTPException(status_code=400, detail="Quantity must be positive")
    try:
        with get_pg_conn() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    UPDATE inventory
                    SET stock = stock - %s, updated_at = NOW()
                    WHERE sku = %s AND stock >= %s
                    RETURNING sku, name, stock, unit_price::float;
                    """,
                    (body.quantity, sku, body.quantity),
                )
                updated = cur.fetchone()
                if not updated:
                    raise HTTPException(status_code=409, detail="Insufficient stock or SKU not found")
            conn.commit()
        INVENTORY_STOCK_LEVEL.labels(sku=sku).set(updated["stock"])
        r = get_redis_client()
        if r:
            r.delete("inventory:all")
        return {"reserved": True, "sku": sku, "remaining_stock": updated["stock"], "unit_price": updated["unit_price"]}
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Stock reservation error", extra={"extra_fields": {"sku": sku, "error": str(exc)}})
        raise HTTPException(status_code=500, detail="Inventory reservation failed")


# Controlled Chaos Endpoints for SRE Live Demos
@app.post("/api/chaos/latency")
def set_latency_chaos(cfg: ChaosLatencyRequest):
    chaos_config["latency_ms"] = max(0, min(10000, cfg.latency_ms))
    chaos_config["force_500"] = cfg.force_500
    CHAOS_ACTIVE.labels(mode="latency").set(1 if chaos_config["latency_ms"] > 0 else 0)
    CHAOS_ACTIVE.labels(mode="force_500").set(1 if cfg.force_500 else 0)
    logger.warning("Chaos latency/error configured", extra={"extra_fields": chaos_config})
    return {"status": "configured", "latency_ms": chaos_config["latency_ms"], "force_500": chaos_config["force_500"]}


@app.post("/api/chaos/cpu-spike")
def trigger_cpu_spike(seconds: int = 15):
    duration = max(1, min(60, seconds))

    def burn_cpu():
        CHAOS_ACTIVE.labels(mode="cpu").set(1)
        end = time.time() + duration
        while time.time() < end:
            _ = math.sqrt(987654321.12345) * math.sin(time.time())
        CHAOS_ACTIVE.labels(mode="cpu").set(0)

    threading.Thread(target=burn_cpu, daemon=True).start()
    logger.warning("Triggered CPU spike for HPA demo", extra={"extra_fields": {"duration_seconds": duration}})
    return {"status": "cpu_spike_started", "duration_seconds": duration}


@app.post("/api/chaos/memory-spike")
def trigger_memory_spike(megabytes: int = 64):
    mb = max(8, min(512, megabytes))
    chaos_config["memory_blocks"].append(bytearray(mb * 1024 * 1024))
    CHAOS_ACTIVE.labels(mode="memory").set(1)
    logger.warning("Allocated memory block for OOMKilled/HighMemory demo", extra={"extra_fields": {"allocated_mb": mb}})
    return {"status": "memory_allocated", "allocated_mb": mb, "blocks": len(chaos_config["memory_blocks"])}


@app.post("/api/chaos/crash")
def trigger_crash():
    logger.critical("FATAL: Unhandled configuration panic triggered for CrashLoopBackOff demo (DB_POOL_MAX=invalid)")

    def delayed_exit():
        time.sleep(0.5)
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=delayed_exit, daemon=True).start()
    return {"status": "crashing_in_500ms", "reason": "CrashLoopBackOff demonstration"}


@app.post("/api/chaos/reset")
def reset_chaos():
    chaos_config["latency_ms"] = 0
    chaos_config["force_500"] = False
    chaos_config["memory_blocks"].clear()
    for mode in ("latency", "force_500", "cpu", "memory"):
        CHAOS_ACTIVE.labels(mode=mode).set(0)
    logger.info("All chaos faults cleared")
    return {"status": "reset"}
