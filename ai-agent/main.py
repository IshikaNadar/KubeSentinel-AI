"""KubeSentinel AI SRE Agent & Control Plane API (FastAPI + LangGraph + Prometheus + Gemini)."""
from __future__ import annotations

import json
import logging
import os
import sys
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, generate_latest
from pydantic import BaseModel

from agents.sre_graph import sre_workflow
from config import settings
from finops.analyzer import generate_finops_report
from remediation.executor import remediation_executor
from storage.postgres_store import incident_store
from tools.k8s_tools import k8s_toolkit

logging.basicConfig(level=logging.INFO, stream=sys.stdout)
logger = logging.getLogger("kubesentinel.ai_agent")

INCIDENTS_DETECTED = Counter("kubesentinel_incidents_detected_total", "Total incidents detected", ["alert_name"])
INCIDENTS_RESOLVED = Counter("kubesentinel_incidents_resolved_total", "Total incidents resolved")
AGENT_PENDING_APPROVALS = Gauge("kubesentinel_pending_approvals", "Incidents awaiting human approval")

app = FastAPI(title="KubeSentinel AI SRE Agent", version="1.3.0")


class AlertmanagerWebhook(BaseModel):
    alerts: List[Dict[str, Any]] = []


class SimulateRequest(BaseModel):
    alert_type: str = "CrashLoopBackOff"
    namespace: str = settings.default_namespace
    workload: str = "inventory-service"


class DecisionRequest(BaseModel):
    approved_by: str = "sre-lead@kubesentinel.ai"


def _sync_pending_gauge() -> None:
    incidents = incident_store.list_incidents(limit=200)
    AGENT_PENDING_APPROVALS.set(sum(1 for i in incidents if i["status"] == "pending_approval"))


def _run_investigation(
    alert_name: str,
    severity: str,
    namespace: str,
    workload: str,
    detected_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    INCIDENTS_DETECTED.labels(alert_name=alert_name).inc()
    start_ts = datetime.now(timezone.utc)
    result = sre_workflow.invoke({
        "alert_name": alert_name,
        "severity": severity,
        "namespace": namespace,
        "workload": workload,
    })
    finish_ts = datetime.now(timezone.utc)
    mttd = round((finish_ts - (detected_at or start_ts)).total_seconds(), 2)

    inc_id = f"INC-{str(uuid.uuid4())[:6].upper()}"
    proposed_action = result.get("proposed_action", "investigate_only")
    status = "pending_approval" if proposed_action in settings.allowed_actions else "investigation_only"

    incident = {
        "id": inc_id,
        "alert_name": alert_name,
        "severity": severity,
        "namespace": namespace,
        "workload": workload,
        "status": status,
        "diagnosis_source": result.get("diagnosis_source", "insufficient_evidence"),
        "diagnosis_source_detail": result.get("diagnosis_source_detail", ""),
        "root_cause": result.get("root_cause", ""),
        "confidence": result.get("confidence"),
        "evidence": result.get("evidence", []),
        "proposed_action": proposed_action,
        "remediation_rationale": result.get("remediation_rationale", ""),
        "remediation_params": result.get("remediation_params", {}),
        "verification_result": None,
        "mttd_seconds": max(0.0, mttd),
        "mttr_seconds": None,
        "created_at": finish_ts.isoformat(),
        "resolved_at": None,
    }
    incident_store.save_incident(incident)
    _sync_pending_gauge()
    remediation_executor.record_audit(
        incident_id=inc_id,
        action=f"investigated:{alert_name}",
        actor=f"ai-agent ({incident['diagnosis_source']})",
        outcome="proposal_created",
        details=incident["root_cause"],
    )
    return incident


@app.get("/healthz")
def healthz():
    return {
        "status": "ok",
        "service": "ai-agent",
        "default_namespace": settings.default_namespace,
        "require_approval": settings.require_human_approval,
        "storage_mode": "postgresql" if incident_store.pg_enabled else "in_memory_fallback",
    }


@app.get("/metrics")
def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/webhook/alertmanager")
def receive_alertmanager_webhook(payload: AlertmanagerWebhook):
    created = []
    for alert in payload.alerts:
        if alert.get("status") == "resolved":
            continue
        labels = alert.get("labels", {})
        alert_name = labels.get("alertname", "UnknownAlert")
        severity = labels.get("severity", "warning")
        namespace = labels.get("namespace") or settings.default_namespace
        workload = (
            labels.get("deployment")
            or labels.get("service")
            or labels.get("job")
            or (labels.get("pod", "inventory-service").split("-")[0])
        )
        detected_at = None
        if alert.get("startsAt"):
            try:
                detected_at = datetime.fromisoformat(alert["startsAt"].replace("Z", "+00:00"))
            except Exception:
                detected_at = None
        created.append(_run_investigation(alert_name, severity, namespace, workload, detected_at=detected_at))
    return {"received": len(payload.alerts), "investigated": len(created), "incidents": created}


@app.post("/api/incidents/simulate")
def simulate_incident(req: SimulateRequest):
    severity = "critical" if req.alert_type in ("CrashLoopBackOff", "OOMKilled") else "warning"
    incident = _run_investigation(req.alert_type, severity, req.namespace, req.workload)
    return {"status": "investigated", "incident": incident}


@app.get("/api/incidents")
def list_incidents():
    return {"incidents": incident_store.list_incidents(limit=50)}


@app.post("/api/incidents/{incident_id}/approve")
def approve_incident(incident_id: str, body: Optional[DecisionRequest] = None):
    actor = body.approved_by if body else "sre-lead@kubesentinel.ai"
    inc = incident_store.get_incident(incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    if inc["status"] not in ("pending_approval", "remediation_failed"):
        raise HTTPException(status_code=400, detail=f"Incident is in state {inc['status']}")

    outcome = remediation_executor.execute_and_verify(inc, actor=actor)
    inc["status"] = outcome["status"]
    inc["verification_result"] = outcome["verification"]["detail"]
    if inc["status"] == "resolved":
        resolved_ts = datetime.now(timezone.utc)
        inc["resolved_at"] = resolved_ts.isoformat()
        try:
            created_ts = datetime.fromisoformat(inc["created_at"].replace("Z", "+00:00"))
            inc["mttr_seconds"] = round((resolved_ts - created_ts).total_seconds(), 2)
        except Exception:
            inc["mttr_seconds"] = None
        INCIDENTS_RESOLVED.inc()

    incident_store.update_incident(inc)
    _sync_pending_gauge()
    return {"incident": inc, "result": outcome}


@app.post("/api/incidents/{incident_id}/reject")
def reject_incident(incident_id: str, body: Optional[DecisionRequest] = None):
    actor = body.approved_by if body else "sre-lead@kubesentinel.ai"
    inc = incident_store.get_incident(incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    if inc["status"] not in ("pending_approval", "remediation_failed"):
        raise HTTPException(status_code=400, detail=f"Incident is in state {inc['status']}")

    inc["status"] = "rejected"
    incident_store.update_incident(inc)
    remediation_executor.record_audit(
        incident_id=incident_id,
        action=f"rejected:{inc['proposed_action']}",
        actor=actor,
        outcome="rejected_by_human",
        details="Human operator rejected proposed automated remediation.",
    )
    _sync_pending_gauge()
    return {"incident": inc}


@app.get("/api/dashboard/summary")
def dashboard_summary():
    incidents = incident_store.list_incidents(limit=200)
    pending = sum(1 for i in incidents if i["status"] == "pending_approval")
    resolved = sum(1 for i in incidents if i["status"] == "resolved")
    confs = [i["confidence"] for i in incidents if i.get("confidence") is not None]
    mttds = [i["mttd_seconds"] for i in incidents if i.get("mttd_seconds") is not None]
    mttrs = [i["mttr_seconds"] for i in incidents if i.get("mttr_seconds") is not None]

    return {
        "default_namespace": settings.default_namespace,
        "storage_mode": "postgresql" if incident_store.pg_enabled else "in_memory_fallback",
        "mttd_seconds": round(sum(mttds) / len(mttds), 1) if mttds else None,
        "mttr_seconds": round(sum(mttrs) / len(mttrs), 1) if mttrs else None,
        "avg_confidence": round(sum(confs) / len(confs), 2) if confs else None,
        "total_incidents": len(incidents),
        "pending_approvals": pending,
        "resolved_incidents": resolved,
        "agent_mode": "vertex_ai" if settings.gcp_project_id else "unconfigured",
    }


@app.get("/api/topology")
def service_topology():
    ns = settings.default_namespace
    incidents = incident_store.list_incidents(limit=50)
    active_degraded = {
        i["workload"]: i["severity"]
        for i in incidents
        if i["status"] in ("pending_approval", "remediation_failed")
    }

    def _k8s_node_status(svc: str) -> str:
        if svc in active_degraded:
            return "down" if active_degraded[svc] == "critical" else "degraded"
        dep = k8s_toolkit.get_deployment_status(namespace=ns, deployment_name=svc)
        if dep.get("available"):
            return "healthy" if dep.get("ready_replicas", 0) > 0 else "down"
        return "unknown"

    nodes = [
        {"id": "frontend", "layer": "EJS Control Plane", "status": _k8s_node_status("frontend"), "blast_radius": "Edge UI"},
        {"id": "user-service", "layer": "Node.js + Express", "status": _k8s_node_status("user-service"), "blast_radius": "Auth / Sessions"},
        {"id": "order-service", "layer": "Node.js + Express", "status": _k8s_node_status("order-service"), "blast_radius": "Checkout Flow"},
        {"id": "inventory-service", "layer": "Python + FastAPI", "status": _k8s_node_status("inventory-service"), "blast_radius": "High (Order Reservations)"},
        {"id": "postgres", "layer": f"In-Cluster PostgreSQL ({ns})", "status": _k8s_node_status("postgres"), "blast_radius": "Critical Data Layer"},
        {"id": "redis", "layer": f"In-Cluster Redis ({ns})", "status": _k8s_node_status("redis"), "blast_radius": "Low (Cache Fallback)"},
    ]
    edges = [
        {"from": "frontend", "to": "user-service"},
        {"from": "frontend", "to": "order-service"},
        {"from": "frontend", "to": "inventory-service"},
        {"from": "order-service", "to": "inventory-service"},
        {"from": "user-service", "to": "postgres"},
        {"from": "order-service", "to": "postgres"},
        {"from": "inventory-service", "to": "postgres"},
        {"from": "inventory-service", "to": "redis"},
    ]
    return {"namespace": ns, "nodes": nodes, "edges": edges}


@app.get("/api/finops/report")
def finops_report():
    return generate_finops_report()


@app.get("/api/audit-logs")
def get_audit_logs():
    return {"logs": incident_store.list_audit_logs(limit=100)}


@app.get("/api/terraform/drift")
def get_terraform_drift():
    """Returns genuine Terraform drift check report if available, else an honest NOT_CHECKED status."""
    path = settings.terraform_drift_report_path
    if path and os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception as exc:
            logger.warning("Failed reading drift report %s: %s", path, exc)

    return {
        "status": "NOT_CHECKED",
        "environment": settings.default_namespace,
        "last_checked_utc": None,
        "detail": (
            "No live Terraform drift report is mounted in this pod. "
            "Run 'terraform plan -refresh-only -detailed-exitcode' from CI (.github/workflows/terraform.yml) "
            "or a restricted backend runner with state access to populate real drift results."
        ),
        "resources": [],
    }
