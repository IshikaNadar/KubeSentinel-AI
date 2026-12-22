from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from storage.postgres_store import incident_store


def _mock_k8s_telemetry():
    return {
        "pod_status": {
            "available": True,
            "mode": "kubernetes",
            "namespace": "dev",
            "pods": [
                {
                    "name": "inventory-service-7f9b8c-abc12",
                    "phase": "Running",
                    "ready": True,
                    "restarts": 2,
                    "waiting_reasons": [],
                    "terminated_reasons": [],
                    "resources": [{"container": "inventory-service", "requests": {"cpu": "100m", "memory": "192Mi"}, "limits": {"cpu": "500m", "memory": "384Mi"}}],
                }
            ],
        },
        "pod_logs": {"available": True, "mode": "kubernetes", "pod": "inventory-service-7f9b8c-abc12", "logs": "ERROR: upstream timeout"},
        "k8s_events": {"available": True, "mode": "kubernetes", "events": [{"type": "Warning", "reason": "Unhealthy", "object": "inventory-service-7f9b8c-abc12", "message": "Readiness probe failed", "count": 2}]},
        "dep_status": {"available": True, "desired_replicas": 2, "ready_replicas": 2, "available_replicas": 2, "updated_replicas": 2, "generation": 2, "observed_generation": 2, "containers": []},
        "dep_history": {"available": True, "revisions": [{"revision": 2, "image": "img:v2"}, {"revision": 1, "image": "img:v1"}]},
    }


def test_health_and_metrics():
    client = TestClient(app)
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert resp.json()["default_namespace"] == "dev"

    m = client.get("/metrics")
    assert m.status_code == 200
    assert "kubesentinel_incidents_detected_total" in m.text


def test_insufficient_evidence_never_fabricates_diagnosis():
    incident_store.clear_memory()
    client = TestClient(app)
    with patch("agents.sre_graph.k8s_toolkit.get_pod_status", return_value={"available": False, "pods": [], "error": "no cluster"}), \
         patch("agents.sre_graph.k8s_toolkit.get_k8s_events", return_value={"available": False, "events": []}), \
         patch("agents.sre_graph.k8s_toolkit.get_deployment_status", return_value={"available": False}), \
         patch("agents.sre_graph.collect_workload_metrics", return_value={"available": False, "metrics": {}, "errors": {"availability": "offline"}}):
        resp = client.post("/api/incidents/simulate", json={"alert_type": "CrashLoopBackOff", "namespace": "dev", "workload": "inventory-service"})
        assert resp.status_code == 200
        inc = resp.json()["incident"]
        assert inc["diagnosis_source"] == "insufficient_evidence"
        assert inc["confidence"] is None
        assert inc["proposed_action"] == "investigate_only"
        assert inc["status"] == "investigation_only"


def test_gemini_diagnosis_approval_and_verified_recovery():
    incident_store.clear_memory()
    client = TestClient(app)
    tk = _mock_k8s_telemetry()

    gemini_payload = (
        {
            "likely_cause": "High p95 latency observed on dev/inventory-service with 2 restarts",
            "confidence": 0.91,
            "evidence": ["p95_latency_seconds=1.82", "Pod restarts=2"],
            "recommended_action": "scale_deployment",
            "remediation_rationale": "Scale from 2 to 4 replicas within dev limits.",
            "recommended_replicas": 4,
        },
        "Gemini (gemini-2.0-flash @ us-central1)",
    )

    with patch("agents.sre_graph.k8s_toolkit.get_pod_status", return_value=tk["pod_status"]), \
         patch("agents.sre_graph.k8s_toolkit.get_pod_logs", return_value=tk["pod_logs"]), \
         patch("agents.sre_graph.k8s_toolkit.get_k8s_events", return_value=tk["k8s_events"]), \
         patch("agents.sre_graph.k8s_toolkit.get_deployment_status", return_value=tk["dep_status"]), \
         patch("agents.sre_graph.k8s_toolkit.get_deployment_history", return_value=tk["dep_history"]), \
         patch("agents.sre_graph.collect_workload_metrics", return_value={"available": True, "metrics": {"p95_latency_seconds": 1.82, "availability": 1.0}}), \
         patch("agents.sre_graph._invoke_gemini_rca", return_value=gemini_payload):
        resp = client.post("/webhook/alertmanager", json={"alerts": [{"status": "firing", "labels": {"alertname": "HighAPILatency", "severity": "warning", "namespace": "dev", "deployment": "inventory-service"}}]})
        assert resp.status_code == 200
        inc = resp.json()["incidents"][0]
        assert inc["diagnosis_source"] == "vertex_ai_gemini"
        assert inc["status"] == "pending_approval"
        assert inc["proposed_action"] == "scale_deployment"

    class _OkResp:
        status_code = 200

    with patch("remediation.executor.k8s_toolkit.scale_deployment", return_value={"executed": True, "replicas": 4}), \
         patch("remediation.executor.k8s_toolkit.wait_for_deployment_rollout", return_value={"ready": True, "detail": "Rollout complete: 4/4 ready"}), \
         patch("remediation.executor.httpx.get", return_value=_OkResp()), \
         patch("remediation.executor.collect_workload_metrics", return_value={"available": True, "metrics": {"availability": 1.0, "p95_latency_seconds": 0.14, "error_rate_5xx_rps": 0.0}}):
        approve = client.post(f"/api/incidents/{inc['id']}/approve", json={"approved_by": "ishika@kubesentinel.ai"})
        assert approve.status_code == 200
        assert approve.json()["incident"]["status"] == "resolved"

    audits = client.get("/api/audit-logs").json()["logs"]
    assert any(a["outcome"] == "verified_healthy" for a in audits)


def test_failed_verification_records_failure_not_success():
    incident_store.clear_memory()
    client = TestClient(app)
    tk = _mock_k8s_telemetry()

    with patch("agents.sre_graph.k8s_toolkit.get_pod_status", return_value=tk["pod_status"]), \
         patch("agents.sre_graph.k8s_toolkit.get_pod_logs", return_value=tk["pod_logs"]), \
         patch("agents.sre_graph.k8s_toolkit.get_k8s_events", return_value=tk["k8s_events"]), \
         patch("agents.sre_graph.k8s_toolkit.get_deployment_status", return_value=tk["dep_status"]), \
         patch("agents.sre_graph.k8s_toolkit.get_deployment_history", return_value=tk["dep_history"]), \
         patch("agents.sre_graph.collect_workload_metrics", return_value={"available": True, "metrics": {"p95_latency_seconds": 1.9, "availability": 1.0}}), \
         patch("agents.sre_graph._invoke_gemini_rca", return_value=(None, "Vertex AI quota exceeded")):
        resp = client.post("/api/incidents/simulate", json={"alert_type": "HighAPILatency", "namespace": "dev", "workload": "inventory-service"})
        inc = resp.json()["incident"]
        assert inc["diagnosis_source"] == "rule_based_fallback"
        assert "Vertex AI quota exceeded" in inc["diagnosis_source_detail"]

    class _OkResp:
        status_code = 200

    # Latency remains above 1.0s SLA after scaling -> must report remediation_failed
    with patch("remediation.executor.k8s_toolkit.scale_deployment", return_value={"executed": True, "replicas": 4}), \
         patch("remediation.executor.k8s_toolkit.wait_for_deployment_rollout", return_value={"ready": True, "detail": "Rollout complete"}), \
         patch("remediation.executor.httpx.get", return_value=_OkResp()), \
         patch("remediation.executor.collect_workload_metrics", return_value={"available": True, "metrics": {"availability": 1.0, "p95_latency_seconds": 2.4, "error_rate_5xx_rps": 0.0}}):
        approve = client.post(f"/api/incidents/{inc['id']}/approve", json={"approved_by": "ishika@kubesentinel.ai"})
        assert approve.status_code == 200
        assert approve.json()["incident"]["status"] == "remediation_failed"


def test_rejection_and_honest_finops_and_drift():
    incident_store.clear_memory()
    client = TestClient(app)

    finops = client.get("/api/finops/report").json()
    assert finops["namespace"] == "dev"
    assert finops["billing_status"] == "unavailable"
    assert finops["allocations_are_estimates"] is True

    drift = client.get("/api/terraform/drift").json()
    assert drift["status"] == "NOT_CHECKED"
    assert drift["resources"] == []
