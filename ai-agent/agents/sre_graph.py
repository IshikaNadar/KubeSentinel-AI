"""LangGraph autonomous SRE investigation workflow powered by Gemini on Vertex AI."""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional, Tuple, TypedDict

from config import settings
from tools.github_tools import analyze_git_diff
from tools.k8s_tools import k8s_toolkit
from tools.prometheus_tools import collect_workload_metrics

logger = logging.getLogger("kubesentinel.sre_graph")


class IncidentState(TypedDict, total=False):
    alert_name: str
    severity: str
    namespace: str
    workload: str
    pod_status: Dict[str, Any]
    pod_logs: Dict[str, Any]
    k8s_events: Dict[str, Any]
    deployment_status: Dict[str, Any]
    deployment_history: Dict[str, Any]
    prometheus_metrics: Dict[str, Any]
    git_diff: Dict[str, Any]
    diagnosis_source: str
    diagnosis_source_detail: str
    root_cause: str
    confidence: Optional[float]
    evidence: List[str]
    proposed_action: str
    remediation_rationale: str
    remediation_params: Dict[str, Any]


def collect_telemetry_node(state: IncidentState) -> IncidentState:
    """Gather real Kubernetes pods/logs/events/deployments, Prometheus metrics, and Git commits."""
    ns = state.get("namespace") or settings.default_namespace
    workload = state.get("workload") or "inventory-service"

    pod_status = k8s_toolkit.get_pod_status(namespace=ns, label_selector=f"app={workload}")
    pods = pod_status.get("pods", [])
    # Prefer an unhealthy/restarting pod first for log extraction
    target_pod = next((p["name"] for p in pods if not p.get("ready") or p.get("restarts", 0) > 0), "")
    if not target_pod and pods:
        target_pod = pods[0]["name"]

    pod_logs = k8s_toolkit.get_pod_logs(namespace=ns, pod_name=target_pod, tail_lines=80)
    k8s_events = k8s_toolkit.get_k8s_events(namespace=ns, workload=workload)
    dep_status = k8s_toolkit.get_deployment_status(namespace=ns, deployment_name=workload)
    dep_history = k8s_toolkit.get_deployment_history(namespace=ns, deployment_name=workload)
    prom = collect_workload_metrics(namespace=ns, workload=workload)
    git_diff = analyze_git_diff(workload=workload)

    return {
        "namespace": ns,
        "workload": workload,
        "pod_status": pod_status,
        "pod_logs": pod_logs,
        "k8s_events": k8s_events,
        "deployment_status": dep_status,
        "deployment_history": dep_history,
        "prometheus_metrics": prom,
        "git_diff": git_diff,
    }


def _has_real_telemetry(state: IncidentState) -> bool:
    """True only when at least one live K8s or Prometheus signal returned actual data."""
    k8s_pods = state.get("pod_status", {})
    k8s_events = state.get("k8s_events", {})
    dep_status = state.get("deployment_status", {})
    prom = state.get("prometheus_metrics", {})

    has_k8s = bool(k8s_pods.get("available") and k8s_pods.get("pods")) or bool(
        k8s_events.get("available") and k8s_events.get("events")
    ) or bool(dep_status.get("available"))
    has_prom = bool(prom.get("available") and prom.get("metrics"))
    return has_k8s or has_prom


def _build_telemetry_payload(state: IncidentState) -> Dict[str, Any]:
    """Compact structured telemetry bundle sent to Gemini."""
    logs_raw = state.get("pod_logs", {}).get("logs", "")
    logs_tail = "\n".join(logs_raw.splitlines()[-35:]) if logs_raw else ""
    return {
        "alert_name": state.get("alert_name"),
        "severity": state.get("severity"),
        "namespace": state.get("namespace"),
        "workload": state.get("workload"),
        "pod_status": state.get("pod_status"),
        "deployment_status": state.get("deployment_status"),
        "deployment_history": state.get("deployment_history"),
        "k8s_events": state.get("k8s_events"),
        "prometheus_metrics": state.get("prometheus_metrics"),
        "pod_logs_tail": logs_tail,
        "git_diff": state.get("git_diff"),
    }


def _invoke_gemini_rca(state: IncidentState) -> Tuple[Optional[Dict[str, Any]], str]:
    """Invokes Gemini through Vertex AI and returns (parsed_json, status_detail)."""
    if not settings.gcp_project_id or "your-gcp-project" in settings.gcp_project_id:
        return None, "GCP_PROJECT_ID is not configured"

    try:
        from langchain_google_vertexai import ChatVertexAI
    except Exception as exc:
        return None, f"langchain_google_vertexai import failed: {exc}"

    telemetry = _build_telemetry_payload(state)
    prompt = (
        "You are KubeSentinel AI, a senior Kubernetes SRE.\n"
        "Analyze ONLY the real telemetry JSON provided below. Do NOT invent metrics, pod names, logs, or events.\n"
        "If the telemetry does not show enough evidence to determine a cause, set likely_cause accordingly and "
        "set recommended_action to 'investigate_only'.\n"
        "Respond ONLY with valid JSON (no markdown fences) containing exact keys:\n"
        '  "likely_cause": string,\n'
        '  "confidence": number between 0.0 and 1.0,\n'
        '  "evidence": array of short strings quoting exact facts from the telemetry,\n'
        '  "recommended_action": one of ["restart_deployment", "scale_deployment", "rollback_deployment", "investigate_only"],\n'
        '  "remediation_rationale": string,\n'
        '  "recommended_replicas": integer or null\n\n'
        f"Telemetry:\n{json.dumps(telemetry, default=str)[:12000]}"
    )

    last_error = ""
    # Try configured Vertex AI location first, then us-central1 fallback if regional model unavailable
    locations = [settings.vertex_ai_location]
    if settings.vertex_ai_location != "us-central1":
        locations.append("us-central1")

    for loc in locations:
        try:
            llm = ChatVertexAI(
                model=settings.gemini_model,
                project=settings.gcp_project_id,
                location=loc,
                max_output_tokens=settings.gemini_max_output_tokens,
                temperature=0.1,
            )
            response = llm.invoke(prompt)
            raw = response.content if isinstance(response.content, str) else str(response.content)
            raw = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            parsed = json.loads(raw)
            return parsed, f"Gemini ({settings.gemini_model} @ {loc})"
        except Exception as exc:
            last_error = f"{loc}: {exc}"
            logger.warning("Vertex AI Gemini call failed in %s: %s", loc, exc)

    return None, f"Vertex AI unavailable ({last_error})"


def _resolve_remediation_params(
    action: str,
    ns: str,
    workload: str,
    dep_status: Dict[str, Any],
    recommended_replicas: Optional[int] = None,
) -> Tuple[str, Dict[str, Any]]:
    """Maps a recommended action to bounded, allowlisted Kubernetes parameters."""
    if action == "rollback_deployment":
        plan = k8s_toolkit.propose_rollback(namespace=ns, deployment_name=workload)
        if plan["action"] == "restart_deployment":
            return "restart_deployment", plan
        return "rollback_deployment", plan

    if action == "scale_deployment":
        current = int(dep_status.get("desired_replicas") or 1)
        target = int(recommended_replicas) if recommended_replicas else min(current + 2, settings.max_replicas_limit)
        target = max(1, min(target, settings.max_replicas_limit))
        return "scale_deployment", {"namespace": ns, "deployment": workload, "replicas": target}

    if action == "restart_deployment":
        return "restart_deployment", {"namespace": ns, "deployment": workload}

    return "investigate_only", {"namespace": ns, "deployment": workload}


def _build_evidence_from_telemetry(state: IncidentState) -> List[str]:
    """Extracts purely factual evidence lines from collected Kubernetes and Prometheus telemetry."""
    evidence: List[str] = []
    ns = state.get("namespace", settings.default_namespace)
    workload = state.get("workload", "")

    dep = state.get("deployment_status", {})
    if dep.get("available"):
        evidence.append(
            f"Deployment {ns}/{workload}: ready={dep.get('ready_replicas', 0)}/{dep.get('desired_replicas', 0)}, "
            f"available={dep.get('available_replicas', 0)}"
        )
        for c in dep.get("containers", []):
            evidence.append(f"Container {c['name']} requests={c.get('requests')} limits={c.get('limits')}")

    pods = state.get("pod_status", {}).get("pods", [])
    for p in pods[:3]:
        reasons = p.get("waiting_reasons") or p.get("terminated_reasons") or []
        evidence.append(
            f"Pod {p['name']}: phase={p['phase']}, ready={p['ready']}, restarts={p['restarts']}, reasons={reasons}"
        )

    events = state.get("k8s_events", {}).get("events", [])
    for ev in events[-3:]:
        evidence.append(f"K8s Event [{ev['type']}/{ev['reason']}]: {ev['message']}")

    prom_metrics = state.get("prometheus_metrics", {}).get("metrics", {})
    if prom_metrics:
        formatted = ", ".join(f"{k}={v}" for k, v in prom_metrics.items())
        evidence.append(f"Prometheus metrics: {formatted}")

    logs = state.get("pod_logs", {}).get("logs", "")
    if logs:
        err_lines = [ln for ln in logs.splitlines() if "error" in ln.lower() or "critical" in ln.lower() or "fatal" in ln.lower()]
        sample = err_lines[-1] if err_lines else logs.splitlines()[-1]
        evidence.append(f"Log tail: {sample[:220]}")

    return evidence


def diagnose_and_propose_node(state: IncidentState) -> IncidentState:
    """Synthesizes evidence into an explainable RCA with explicit diagnosis_source transparency."""
    ns = state.get("namespace") or settings.default_namespace
    workload = state.get("workload") or "inventory-service"
    alert = state.get("alert_name", "UnknownAlert")
    dep_status = state.get("deployment_status", {})

    if not _has_real_telemetry(state):
        k8s_err = state.get("pod_status", {}).get("error") or "No pods/events returned"
        prom_err = ", ".join(state.get("prometheus_metrics", {}).get("errors", {}).values()) or "No metrics returned"
        return {
            "diagnosis_source": "insufficient_evidence",
            "diagnosis_source_detail": f"Cannot establish diagnosis without live telemetry (K8s: {k8s_err}; Prometheus: {prom_err})",
            "root_cause": f"Insufficient live telemetry to diagnose {alert} on {ns}/{workload}.",
            "confidence": None,
            "evidence": [
                f"Kubernetes API status: {k8s_err}",
                f"Prometheus status: {prom_err}",
            ],
            "proposed_action": "investigate_only",
            "remediation_rationale": "Verify in-cluster RBAC, Prometheus connectivity, and workload labels before taking action.",
            "remediation_params": {"namespace": ns, "deployment": workload},
        }

    gemini_result, source_detail = _invoke_gemini_rca(state)
    if gemini_result:
        raw_action = gemini_result.get("recommended_action", "investigate_only")
        action, params = _resolve_remediation_params(
            raw_action,
            ns,
            workload,
            dep_status,
            gemini_result.get("recommended_replicas"),
        )
        conf_val = gemini_result.get("confidence")
        confidence = round(max(0.0, min(1.0, float(conf_val))), 2) if conf_val is not None else None
        ev_list = [str(e) for e in (gemini_result.get("evidence") or [])] or _build_evidence_from_telemetry(state)
        return {
            "diagnosis_source": "vertex_ai_gemini",
            "diagnosis_source_detail": source_detail,
            "root_cause": gemini_result.get("likely_cause", "Diagnosis generated by Gemini"),
            "confidence": confidence,
            "evidence": ev_list,
            "proposed_action": action,
            "remediation_rationale": gemini_result.get("remediation_rationale", ""),
            "remediation_params": params,
        }

    # Rule-based fallback grounded strictly in collected telemetry (never fabricated claims)
    evidence = _build_evidence_from_telemetry(state)
    pods = state.get("pod_status", {}).get("pods", [])
    prom_metrics = state.get("prometheus_metrics", {}).get("metrics", {})
    waiting = [r for p in pods for r in p.get("waiting_reasons", [])]
    terminated = [r for p in pods for r in p.get("terminated_reasons", [])]
    total_restarts = sum(p.get("restarts", 0) for p in pods)
    p95 = prom_metrics.get("p95_latency_seconds")
    err_5xx = prom_metrics.get("error_rate_5xx_rps")
    avail = prom_metrics.get("availability")

    if "OOMKilled" in terminated or "OOM" in alert:
        cause = f"Observed OOMKilled / memory pressure on {ns}/{workload} (restarts={total_restarts})."
        raw_action = "rollback_deployment"
        rationale = "Roll back to previous healthy revision (or restart if single revision) to restore memory headroom."
        conf = 0.78 if "OOMKilled" in terminated else 0.55
    elif "CrashLoopBackOff" in waiting or total_restarts > 0 or "CrashLoop" in alert:
        cause = f"Container instability detected on {ns}/{workload} (waiting={waiting}, restarts={total_restarts})."
        raw_action = "rollback_deployment"
        rationale = "Roll back to previous ReplicaSet revision if a recent rollout failed, or perform a bounded rolling restart."
        conf = 0.76 if waiting or total_restarts > 0 else 0.52
    elif (p95 is not None and p95 > settings.latency_sla_seconds) or "Latency" in alert:
        p95_text = f"p95={p95}s" if p95 is not None else "p95 unavailable in Prometheus window"
        cause = f"Latency/throughput pressure on {ns}/{workload} ({p95_text}, 5xx_rps={err_5xx})."
        raw_action = "scale_deployment"
        rationale = "Scale deployment replicas within configured bounds to distribute load and check post-scale p95 latency."
        conf = 0.74 if p95 is not None else 0.48
    elif avail == 0 or (err_5xx is not None and err_5xx > 0):
        cause = f"Service health degradation observed in Prometheus (availability={avail}, 5xx_rps={err_5xx})."
        raw_action = "restart_deployment"
        rationale = "Perform a rolling restart of the deployment and verify /readyz + Prometheus availability."
        conf = 0.70
    else:
        cause = f"Telemetry collected for {ns}/{workload}; no automated fault signature confirmed by rule analyzer."
        raw_action = "investigate_only"
        rationale = "Review collected pod status, logs, and Prometheus metrics manually."
        conf = 0.40

    action, params = _resolve_remediation_params(raw_action, ns, workload, dep_status)
    return {
        "diagnosis_source": "rule_based_fallback",
        "diagnosis_source_detail": source_detail,
        "root_cause": cause,
        "confidence": conf,
        "evidence": evidence,
        "proposed_action": action,
        "remediation_rationale": rationale,
        "remediation_params": params,
    }


def build_sre_graph():
    """Compiles the LangGraph investigation pipeline."""
    from langgraph.graph import END, START, StateGraph

    builder = StateGraph(IncidentState)
    builder.add_node("collect_telemetry", collect_telemetry_node)
    builder.add_node("diagnose_and_propose", diagnose_and_propose_node)
    builder.add_edge(START, "collect_telemetry")
    builder.add_edge("collect_telemetry", "diagnose_and_propose")
    builder.add_edge("diagnose_and_propose", END)
    return builder.compile()


sre_workflow = build_sre_graph()
