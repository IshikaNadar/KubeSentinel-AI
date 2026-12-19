from fastapi.testclient import TestClient

from main import INCIDENTS, app


def test_health_and_metrics():
    client = TestClient(app)
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    m = client.get("/metrics")
    assert m.status_code == 200
    assert "kubesentinel_incidents_detected_total" in m.text


def test_alertmanager_investigation_and_approval_flow():
    INCIDENTS.clear()
    client = TestClient(app)

    webhook_payload = {
        "alerts": [
            {
                "status": "firing",
                "labels": {
                    "alertname": "CrashLoopBackOff",
                    "severity": "critical",
                    "namespace": "prod",
                    "deployment": "inventory-service",
                },
            }
        ]
    }
    resp = client.post("/webhook/alertmanager", json=webhook_payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["investigated"] == 1
    inc = data["incidents"][0]
    assert inc["status"] == "pending_approval"
    assert inc["proposed_action"] == "rollback_deployment"

    # Approve remediation
    approve = client.post(f"/api/incidents/{inc['id']}/approve", json={"approved_by": "test-sre"})
    assert approve.status_code == 200
    assert approve.json()["incident"]["status"] == "resolved"

    # Audit log must record both investigation and verification
    audits = client.get("/api/audit-logs").json()["logs"]
    assert len(audits) >= 2


def test_finops_report():
    client = TestClient(app)
    resp = client.get("/api/finops/report")
    assert resp.status_code == 200
    body = resp.json()
    assert body["budget_inr"] == 28000
    assert len(body["recommendations"]) >= 3
