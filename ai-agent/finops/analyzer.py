"""FinOps intelligence module: live namespace rightsizing + honest BigQuery billing status."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

from config import settings
from tools.k8s_tools import k8s_toolkit
from tools.prometheus_tools import get_prometheus_metrics

logger = logging.getLogger("kubesentinel.finops")

BIGQUERY_BILLING_SQL = """
SELECT
  service.description AS gcp_service,
  sku.description AS sku_name,
  ROUND(SUM(cost) + SUM(IFNULL((SELECT SUM(c.amount) FROM UNNEST(credits) c), 0)), 2) AS net_cost_inr
FROM `{project}.billing_export.gcp_billing_export_v1_*`
WHERE usage_start_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 DAY)
GROUP BY 1, 2
ORDER BY net_cost_inr DESC
LIMIT 20;
"""


def _parse_cpu_cores(cpu_str: str) -> Optional[float]:
    if not cpu_str:
        return None
    if cpu_str.endswith("m"):
        return float(cpu_str[:-1]) / 1000.0
    return float(cpu_str)


def _parse_mem_mib(mem_str: str) -> Optional[float]:
    if not mem_str:
        return None
    if mem_str.endswith("Mi"):
        return float(mem_str[:-2])
    if mem_str.endswith("Gi"):
        return float(mem_str[:-2]) * 1024.0
    if mem_str.endswith("Ki"):
        return float(mem_str[:-2]) / 1024.0
    return float(mem_str) / (1024.0 * 1024.0)


def _query_bigquery_billing() -> Tuple[Optional[List[Dict[str, Any]]], str]:
    if not settings.gcp_project_id or "your-gcp-project" in settings.gcp_project_id:
        return None, "GCP_PROJECT_ID not configured"
    try:
        from google.cloud import bigquery

        client = bigquery.Client(project=settings.gcp_project_id)
        sql = BIGQUERY_BILLING_SQL.format(project=settings.gcp_project_id)
        rows = client.query(sql).result()
        return [dict(row) for row in rows], "connected"
    except Exception as exc:
        logger.info("BigQuery billing export unavailable: %s", exc)
        return None, f"Unavailable ({exc})"


def _live_namespace_usage(ns: str) -> Tuple[Dict[str, float], Dict[str, float], bool]:
    """Queries Prometheus container CPU/memory usage by pod in the configured namespace."""
    cpu_res = get_prometheus_metrics(
        f'sum(rate(container_cpu_usage_seconds_total{{namespace="{ns}",container!=""}}[15m])) by (pod)'
    )
    mem_res = get_prometheus_metrics(
        f'sum(container_memory_working_set_bytes{{namespace="{ns}",container!=""}}) by (pod)'
    )
    cpu_by_pod: Dict[str, float] = {}
    mem_by_pod: Dict[str, float] = {}

    for item in cpu_res.get("results", []):
        pod = item.get("metric", {}).get("pod", "")
        if pod:
            cpu_by_pod[pod] = round(float(item["value"][1]), 4)
    for item in mem_res.get("results", []):
        pod = item.get("metric", {}).get("pod", "")
        if pod:
            mem_by_pod[pod] = round(float(item["value"][1]) / (1024.0 * 1024.0), 1)

    return cpu_by_pod, mem_by_pod, bool(cpu_res.get("available") or mem_res.get("available"))


def generate_finops_report() -> Dict[str, Any]:
    """Combines live K8s requests vs Prometheus utilization with honest billing status."""
    ns = settings.default_namespace
    bq_rows, bq_status = _query_bigquery_billing()
    deployments = k8s_toolkit.list_deployments(namespace=ns)
    cpu_by_pod, mem_by_pod, prom_available = _live_namespace_usage(ns)

    allocations = [
        {"category": "Main GCP Infrastructure (GKE)", "amount_inr": 15000, "notes": "Estimated budget ceiling for asia-south2 Spot GKE"},
        {"category": "Managed Database & Caching", "amount_inr": 3000, "notes": "Estimated ceiling (currently ₹0: dev uses in-cluster Postgres/Redis)"},
        {"category": "AI & Observability", "amount_inr": 2000, "notes": "Estimated ceiling for Vertex AI Gemini Flash + self-hosted Prometheus"},
        {"category": "Network & Storage Reserve", "amount_inr": 2000, "notes": "Estimated ceiling for Artifact Registry + LoadBalancers"},
        {"category": "Emergency Reserve", "amount_inr": 6000, "notes": "Buffer within ₹28,000 trial ceiling"},
    ]

    recommendations: List[Dict[str, Any]] = []
    for dep in deployments:
        name = dep["name"]
        req_cpu = _parse_cpu_cores(dep["requests"].get("cpu", ""))
        req_mem = _parse_mem_mib(dep["requests"].get("memory", ""))
        matching_cpu = [v for pod, v in cpu_by_pod.items() if pod.startswith(name)]
        matching_mem = [v for pod, v in mem_by_pod.items() if pod.startswith(name)]

        obs_cpu = round(sum(matching_cpu) / len(matching_cpu), 4) if matching_cpu else None
        obs_mem = round(sum(matching_mem) / len(matching_mem), 1) if matching_mem else None

        if req_cpu and obs_cpu is not None and obs_cpu < req_cpu * 0.35:
            suggested_cpu_m = max(50, int(round(obs_cpu * 1000 * 1.5, -1)))
            suggested_mem_mi = max(64, int(round((obs_mem or 128) * 1.4)))
            recommendations.append({
                "resource": f"{ns}/{name} (Live K8s + Prometheus)",
                "finding": (
                    f"Requests {int(req_cpu*1000)}m CPU / {int(req_mem or 0)}Mi RAM; "
                    f"observed average {int(obs_cpu*1000)}m CPU / {obs_mem or 'N/A'}Mi RAM."
                ),
                "monthly_savings_inr": None,
                "is_estimate": False,
                "suggested_patch": (
                    f"resources:\n  requests:\n    cpu: {suggested_cpu_m}m\n    memory: {suggested_mem_mi}Mi"
                ),
            })

    actual_spend_inr = (
        round(sum(float(r.get("net_cost_inr", 0)) for r in bq_rows), 2)
        if bq_rows is not None
        else None
    )

    return {
        "namespace": ns,
        "budget_inr": 28000,
        "actual_spend_inr": actual_spend_inr,
        "billing_status": "connected" if bq_rows is not None else "unavailable",
        "billing_detail": bq_status,
        "prometheus_utilization_available": prom_available and bool(cpu_by_pod or mem_by_pod),
        "deployments_analyzed": len(deployments),
        "bigquery_top_costs": bq_rows or [],
        "allocations": allocations,
        "allocations_are_estimates": True,
        "recommendations": recommendations,
        "safety_policy": "Read-only FinOps advisor: never deletes infrastructure automatically; generates patches for PR review.",
    }
