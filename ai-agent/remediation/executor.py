"""Guarded remediation execution, real rollout + metric verification, and persistent audit logging."""
from __future__ import annotations

import logging
from typing import Any, Dict

import httpx

from config import settings
from storage.postgres_store import incident_store
from tools.k8s_tools import k8s_toolkit
from tools.prometheus_tools import collect_workload_metrics

logger = logging.getLogger("kubesentinel.executor")


class RemediationExecutor:
    """Executes only human-approved, allowlisted remediations and verifies true Kubernetes recovery."""

    def record_audit(self, incident_id: str, action: str, actor: str, outcome: str, details: str = "") -> None:
        incident_store.record_audit(
            incident_id=incident_id,
            action=action,
            actor=actor,
            outcome=outcome,
            details=details,
        )

    def _verify_workload_health(self, ns: str, workload: str, alert_name: str) -> Dict[str, Any]:
        """Verifies K8s rollout readiness, HTTP /readyz, and Prometheus post-remediation metrics."""
        checks = []

        # 1. Wait for Kubernetes Deployment rollout readiness
        rollout = k8s_toolkit.wait_for_deployment_rollout(
            namespace=ns,
            deployment_name=workload,
            timeout_seconds=settings.rollout_timeout_seconds,
        )
        checks.append(rollout["detail"])
        if not rollout["ready"]:
            return {"healthy": False, "detail": " | ".join(checks)}

        # 2. Verify HTTP readiness (/readyz or /healthz)
        url_map = {
            "inventory-service": f"{settings.inventory_url}/readyz",
            "order-service": f"{settings.order_url}/readyz",
            "user-service": f"{settings.user_url}/readyz",
            "frontend": f"{settings.frontend_url}/readyz",
        }
        target_url = url_map.get(workload)
        if target_url:
            try:
                resp = httpx.get(target_url, timeout=4.0)
                if resp.status_code != 200:
                    checks.append(f"Readiness probe failed: {target_url} returned HTTP {resp.status_code}")
                    return {"healthy": False, "detail": " | ".join(checks)}
                checks.append(f"Readiness probe passed: HTTP 200 from {target_url}")
            except Exception as exc:
                checks.append(f"Readiness probe unreachable ({target_url}): {exc}")
                return {"healthy": False, "detail": " | ".join(checks)}

        # 3. Verify Prometheus post-remediation metrics (never mask latency/5xx faults)
        prom = collect_workload_metrics(namespace=ns, workload=workload)
        if prom.get("available"):
            m = prom.get("metrics", {})
            p95 = m.get("p95_latency_seconds")
            err_5xx = m.get("error_rate_5xx_rps")
            avail = m.get("availability")
            checks.append(f"Post-action Prometheus: avail={avail}, p95={p95}s, 5xx_rps={err_5xx}")

            if avail == 0:
                return {"healthy": False, "detail": " | ".join(checks) + " (Target still down in Prometheus)"}
            if "Latency" in alert_name and p95 is not None and p95 > settings.latency_sla_seconds:
                return {
                    "healthy": False,
                    "detail": " | ".join(checks) + f" (p95 latency {p95}s still exceeds {settings.latency_sla_seconds}s SLA)",
                }
            if err_5xx is not None and err_5xx > 0.1:
                return {"healthy": False, "detail": " | ".join(checks) + " (5xx error rate still elevated)"}
        else:
            checks.append("Prometheus metrics check skipped (Prometheus unreachable)")

        return {"healthy": True, "detail": " | ".join(checks)}

    def execute_and_verify(self, incident: Dict[str, Any], actor: str) -> Dict[str, Any]:
        """Enforces allowlists, runs approved Kubernetes remediation, and verifies real recovery."""
        action = incident.get("proposed_action", "")
        params = incident.get("remediation_params", {})
        ns = incident.get("namespace") or settings.default_namespace
        workload = incident.get("workload", "inventory-service")

        if ns not in settings.allowed_namespaces:
            detail = f"Blocked: namespace '{ns}' not in ALLOWED_NAMESPACES {sorted(settings.allowed_namespaces)}"
            self.record_audit(incident["id"], f"blocked:{action}", actor, "rejected_by_policy", detail)
            return {"execution": {"executed": False}, "verification": {"healthy": False, "detail": detail}, "status": "remediation_failed"}

        if action not in settings.allowed_actions:
            detail = f"Blocked: action '{action}' is not in allowlist {sorted(settings.allowed_actions)}"
            self.record_audit(incident["id"], f"blocked:{action}", actor, "rejected_by_policy", detail)
            return {"execution": {"executed": False}, "verification": {"healthy": False, "detail": detail}, "status": "remediation_failed"}

        try:
            if action == "restart_deployment":
                exec_res = k8s_toolkit.restart_deployment(namespace=ns, deployment_name=workload)
            elif action == "rollback_deployment":
                exec_res = k8s_toolkit.execute_rollback(
                    namespace=ns,
                    deployment_name=workload,
                    target_image=params.get("target_image", ""),
                )
            elif action == "scale_deployment":
                exec_res = k8s_toolkit.scale_deployment(
                    namespace=ns,
                    deployment_name=workload,
                    replicas=int(params.get("replicas", 2)),
                )
            else:
                raise ValueError(f"Unsupported action: {action}")
        except Exception as exc:
            detail = f"Execution failed for {action} on {ns}/{workload}: {exc}"
            logger.error(detail)
            self.record_audit(incident["id"], f"{action} ({ns}/{workload})", actor, "execution_failed", detail)
            return {
                "execution": {"executed": False, "error": str(exc)},
                "verification": {"healthy": False, "detail": detail},
                "status": "remediation_failed",
            }

        verification = self._verify_workload_health(ns=ns, workload=workload, alert_name=incident.get("alert_name", ""))
        outcome = "verified_healthy" if verification["healthy"] else "verification_failed"
        self.record_audit(
            incident_id=incident["id"],
            action=f"{action} ({ns}/{workload})",
            actor=actor,
            outcome=outcome,
            details=verification["detail"],
        )
        return {
            "execution": exec_res,
            "verification": verification,
            "status": "resolved" if verification["healthy"] else "remediation_failed",
        }


remediation_executor = RemediationExecutor()
