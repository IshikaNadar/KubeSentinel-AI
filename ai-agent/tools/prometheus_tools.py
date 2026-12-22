"""Real Prometheus PromQL query & workload telemetry collector for KubeSentinel AI."""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

import httpx

from config import settings

logger = logging.getLogger("kubesentinel.prometheus_tools")


def get_prometheus_metrics(promql: str) -> Dict[str, Any]:
    """Executes an instant PromQL query against Prometheus without fabricating fake data."""
    url = f"{settings.prometheus_url.rstrip('/')}/api/v1/query"
    try:
        resp = httpx.get(url, params={"query": promql}, timeout=4.0)
        resp.raise_for_status()
        payload = resp.json()
        results = payload.get("data", {}).get("result", [])
        return {
            "available": True,
            "mode": "prometheus",
            "query": promql,
            "status": payload.get("status"),
            "results": results,
        }
    except Exception as exc:
        logger.warning("Prometheus query failed for '%s': %s", promql, exc)
        return {
            "available": False,
            "mode": "unavailable",
            "query": promql,
            "status": "error",
            "results": [],
            "error": str(exc),
        }


def _extract_scalar(prom_resp: Dict[str, Any]) -> Optional[float]:
    if not prom_resp.get("available"):
        return None
    results = prom_resp.get("results") or []
    if not results:
        return None
    try:
        val = float(results[0]["value"][1])
        if val != val:  # NaN check (e.g. histogram_quantile with zero traffic)
            return None
        return round(val, 4)
    except Exception:
        return None


def collect_workload_metrics(namespace: str, workload: str) -> Dict[str, Any]:
    """Collects real Prometheus metrics for a workload, reporting only metrics actually present."""
    queries = {
        "availability": f'max(up{{job="{workload}"}})',
        "request_rate_rps": f'sum(rate(http_requests_total{{service="{workload}"}}[2m]))',
        "error_rate_5xx_rps": f'sum(rate(http_requests_total{{service="{workload}",status=~"5.."}}[2m]))',
        "p95_latency_seconds": f'histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{{service="{workload}"}}[2m])) by (le))',
        "cpu_usage_cores": f'sum(rate(container_cpu_usage_seconds_total{{namespace="{namespace}",pod=~"{workload}.*",container!=""}}[2m]))',
        "memory_usage_bytes": f'sum(container_memory_working_set_bytes{{namespace="{namespace}",pod=~"{workload}.*",container!=""}})',
        "process_cpu_seconds_rate": f'sum(rate(process_cpu_seconds_total{{job="{workload}"}}[2m]))',
        "process_memory_bytes": f'sum(process_resident_memory_bytes{{job="{workload}"}})',
        "pod_restarts_total": f'sum(kube_pod_container_status_restarts_total{{namespace="{namespace}",pod=~"{workload}.*"}})',
    }

    metrics: Dict[str, Any] = {}
    errors: Dict[str, str] = {}
    prometheus_reachable = False

    for name, promql in queries.items():
        res = get_prometheus_metrics(promql)
        if res.get("available"):
            prometheus_reachable = True
            val = _extract_scalar(res)
            if val is not None:
                metrics[name] = val
        elif res.get("error"):
            errors[name] = res["error"]

    return {
        "available": prometheus_reachable,
        "namespace": namespace,
        "workload": workload,
        "metrics": metrics,
        "errors": errors,
    }
