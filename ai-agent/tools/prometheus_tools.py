"""Prometheus metrics query tool for KubeSentinel AI."""
from __future__ import annotations

import logging
from typing import Any, Dict

import httpx

from config import settings

logger = logging.getLogger("kubesentinel.prometheus_tools")


def get_prometheus_metrics(promql: str) -> Dict[str, Any]:
    """Executes an instant PromQL query against Prometheus with safe fallback."""
    url = f"{settings.prometheus_url.rstrip('/')}/api/v1/query"
    try:
        resp = httpx.get(url, params={"query": promql}, timeout=4.0)
        resp.raise_for_status()
        payload = resp.json()
        return {
            "mode": "prometheus",
            "query": promql,
            "status": payload.get("status"),
            "results": payload.get("data", {}).get("result", []),
        }
    except Exception as exc:
        logger.info("Prometheus unreachable (%s), returning contextual baseline for %s", exc, promql)
        return {
            "mode": "simulation",
            "query": promql,
            "status": "simulated",
            "results": [
                {
                    "metric": {"service": "inventory-service", "namespace": "prod"},
                    "value": [0, "0.92"],
                }
            ],
        }
