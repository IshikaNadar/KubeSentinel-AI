"""Real Kubernetes inspection and bounded remediation tools for KubeSentinel AI."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List

from config import settings

logger = logging.getLogger("kubesentinel.k8s_tools")


class K8sToolkit:
    """Wraps Kubernetes CoreV1, AppsV1, and AutoscalingV2 APIs with strict safety checks."""

    def __init__(self) -> None:
        self.in_cluster = False
        self.core_v1 = None
        self.apps_v1 = None
        self.autoscaling_v2 = None
        self.init_error: str | None = None
        self._init_client()

    def _init_client(self) -> None:
        try:
            from kubernetes import client, config

            try:
                config.load_incluster_config()
                self.in_cluster = True
            except Exception:
                config.load_kube_config()
            self.core_v1 = client.CoreV1Api()
            self.apps_v1 = client.AppsV1Api()
            self.autoscaling_v2 = client.AutoscalingV2Api()
            self.init_error = None
            logger.info("Kubernetes client initialized (in_cluster=%s)", self.in_cluster)
        except Exception as exc:
            self.core_v1 = None
            self.apps_v1 = None
            self.autoscaling_v2 = None
            self.init_error = str(exc)
            logger.warning("Kubernetes API client unavailable: %s", exc)

    def _validate_namespace(self, namespace: str) -> None:
        if namespace not in settings.allowed_namespaces:
            raise PermissionError(
                f"Namespace '{namespace}' is outside ALLOWED_NAMESPACES {sorted(settings.allowed_namespaces)}"
            )

    def get_pod_status(self, namespace: str | None = None, label_selector: str = "") -> Dict[str, Any]:
        """Retrieves pod phases, readiness, restart counts, termination reasons, and resource specs."""
        ns = namespace or settings.default_namespace
        self._validate_namespace(ns)
        if not self.core_v1:
            return {"available": False, "mode": "unavailable", "namespace": ns, "pods": [], "error": self.init_error}

        try:
            pods = self.core_v1.list_namespaced_pod(namespace=ns, label_selector=label_selector)
            items: List[Dict[str, Any]] = []
            for p in pods.items:
                statuses = p.status.container_statuses or []
                restarts = sum(cs.restart_count for cs in statuses)
                waiting_reasons = [
                    cs.state.waiting.reason for cs in statuses if cs.state and cs.state.waiting and cs.state.waiting.reason
                ]
                terminated_reasons = [
                    cs.last_state.terminated.reason
                    for cs in statuses
                    if cs.last_state and cs.last_state.terminated and cs.last_state.terminated.reason
                ]
                containers_resources = []
                for c in p.spec.containers:
                    res = c.resources
                    containers_resources.append({
                        "container": c.name,
                        "requests": dict(res.requests) if res and res.requests else {},
                        "limits": dict(res.limits) if res and res.limits else {},
                    })
                items.append({
                    "name": p.metadata.name,
                    "phase": p.status.phase,
                    "ready": all(cs.ready for cs in statuses) if statuses else False,
                    "restarts": restarts,
                    "waiting_reasons": waiting_reasons,
                    "terminated_reasons": terminated_reasons,
                    "resources": containers_resources,
                })
            return {"available": True, "mode": "kubernetes", "namespace": ns, "pods": items}
        except Exception as exc:
            logger.error("Failed to list pods in %s: %s", ns, exc)
            return {"available": False, "mode": "error", "namespace": ns, "pods": [], "error": str(exc)}

    def get_pod_logs(self, namespace: str | None = None, pod_name: str = "", tail_lines: int = 80) -> Dict[str, Any]:
        """Fetches recent container logs (preferring previous crashed container logs if present)."""
        ns = namespace or settings.default_namespace
        self._validate_namespace(ns)
        if not self.core_v1 or not pod_name:
            return {
                "available": False,
                "mode": "unavailable",
                "pod": pod_name,
                "logs": "",
                "error": self.init_error or "No pod name resolved",
            }

        try:
            logs = self.core_v1.read_namespaced_pod_log(
                name=pod_name,
                namespace=ns,
                tail_lines=tail_lines,
                previous=True,
            )
            source = "previous_container"
        except Exception:
            try:
                logs = self.core_v1.read_namespaced_pod_log(
                    name=pod_name,
                    namespace=ns,
                    tail_lines=tail_lines,
                )
                source = "current_container"
            except Exception as exc:
                return {"available": False, "mode": "error", "pod": pod_name, "logs": "", "error": str(exc)}

        return {"available": True, "mode": "kubernetes", "source": source, "pod": pod_name, "logs": logs}

    def get_k8s_events(self, namespace: str | None = None, workload: str = "") -> Dict[str, Any]:
        """Inspects Kubernetes Warning and recent Normal events for the target workload."""
        ns = namespace or settings.default_namespace
        self._validate_namespace(ns)
        if not self.core_v1:
            return {"available": False, "mode": "unavailable", "namespace": ns, "events": [], "error": self.init_error}

        try:
            events = self.core_v1.list_namespaced_event(namespace=ns)
            filtered: List[Dict[str, Any]] = []
            for ev in events.items:
                obj_name = ev.involved_object.name or ""
                if workload and workload not in obj_name:
                    continue
                filtered.append({
                    "type": ev.type,
                    "reason": ev.reason,
                    "object": obj_name,
                    "message": ev.message,
                    "count": ev.count or 1,
                })
            warnings = [e for e in filtered if e["type"] == "Warning"]
            recent = (warnings[-15:] + [e for e in filtered if e["type"] != "Warning"][-5:])
            return {"available": True, "mode": "kubernetes", "namespace": ns, "events": recent}
        except Exception as exc:
            logger.error("Failed to list events in %s: %s", ns, exc)
            return {"available": False, "mode": "error", "namespace": ns, "events": [], "error": str(exc)}

    def get_deployment_status(self, namespace: str | None = None, deployment_name: str = "inventory-service") -> Dict[str, Any]:
        """Fetches live Deployment replica status, resource specs, and conditions."""
        ns = namespace or settings.default_namespace
        self._validate_namespace(ns)
        if not self.apps_v1:
            return {"available": False, "mode": "unavailable", "deployment": deployment_name, "error": self.init_error}

        try:
            dep = self.apps_v1.read_namespaced_deployment(name=deployment_name, namespace=ns)
            containers = [
                {
                    "name": c.name,
                    "image": c.image,
                    "requests": dict(c.resources.requests) if c.resources and c.resources.requests else {},
                    "limits": dict(c.resources.limits) if c.resources and c.resources.limits else {},
                }
                for c in dep.spec.template.spec.containers
            ]
            conditions = [
                {"type": cond.type, "status": cond.status, "reason": cond.reason, "message": cond.message}
                for cond in (dep.status.conditions or [])
            ]
            return {
                "available": True,
                "mode": "kubernetes",
                "namespace": ns,
                "deployment": deployment_name,
                "desired_replicas": dep.spec.replicas or 0,
                "ready_replicas": dep.status.ready_replicas or 0,
                "available_replicas": dep.status.available_replicas or 0,
                "updated_replicas": dep.status.updated_replicas or 0,
                "generation": dep.metadata.generation or 0,
                "observed_generation": dep.status.observed_generation or 0,
                "containers": containers,
                "conditions": conditions,
            }
        except Exception as exc:
            return {"available": False, "mode": "error", "namespace": ns, "deployment": deployment_name, "error": str(exc)}

    def list_deployments(self, namespace: str | None = None) -> List[Dict[str, Any]]:
        """Lists all Deployments and their container requests/limits in a namespace (for FinOps)."""
        ns = namespace or settings.default_namespace
        self._validate_namespace(ns)
        if not self.apps_v1:
            return []
        try:
            deps = self.apps_v1.list_namespaced_deployment(namespace=ns)
            results = []
            for dep in deps.items:
                c = dep.spec.template.spec.containers[0]
                res = c.resources
                results.append({
                    "name": dep.metadata.name,
                    "namespace": ns,
                    "replicas": dep.spec.replicas or 1,
                    "requests": dict(res.requests) if res and res.requests else {},
                    "limits": dict(res.limits) if res and res.limits else {},
                })
            return results
        except Exception as exc:
            logger.error("Failed to list deployments in %s: %s", ns, exc)
            return []

    def get_deployment_history(self, namespace: str | None = None, deployment_name: str = "inventory-service") -> Dict[str, Any]:
        """Checks recent ReplicaSet revisions and image tags for a Deployment."""
        ns = namespace or settings.default_namespace
        self._validate_namespace(ns)
        if not self.apps_v1:
            return {
                "available": False,
                "mode": "unavailable",
                "deployment": deployment_name,
                "revisions": [],
                "error": self.init_error,
            }

        try:
            dep = self.apps_v1.read_namespaced_deployment(name=deployment_name, namespace=ns)
            rs_list = self.apps_v1.list_namespaced_replica_set(namespace=ns)
            revisions = []
            for rs in rs_list.items:
                owners = rs.metadata.owner_references or []
                if any(o.name == deployment_name for o in owners):
                    rev = (rs.metadata.annotations or {}).get("deployment.kubernetes.io/revision", "0")
                    img = rs.spec.template.spec.containers[0].image
                    revisions.append({"revision": int(rev), "replica_set": rs.metadata.name, "image": img})
            revisions.sort(key=lambda r: r["revision"], reverse=True)
            return {
                "available": True,
                "mode": "kubernetes",
                "deployment": deployment_name,
                "current_replicas": dep.spec.replicas,
                "revisions": revisions[:5],
            }
        except Exception as exc:
            return {"available": False, "mode": "error", "deployment": deployment_name, "revisions": [], "error": str(exc)}

    def propose_rollback(self, namespace: str | None = None, deployment_name: str = "inventory-service") -> Dict[str, Any]:
        """Identifies the previous ReplicaSet revision for rollback, if one exists."""
        ns = namespace or settings.default_namespace
        history = self.get_deployment_history(namespace=ns, deployment_name=deployment_name)
        revisions = history.get("revisions", [])
        if len(revisions) >= 2:
            target_rev = revisions[1]
            return {
                "action": "rollback_deployment",
                "namespace": ns,
                "deployment": deployment_name,
                "target_revision": target_rev["revision"],
                "target_image": target_rev["image"],
            }
        current_img = revisions[0]["image"] if revisions else ""
        return {
            "action": "restart_deployment",
            "namespace": ns,
            "deployment": deployment_name,
            "note": f"Only 1 revision exists ({current_img}); rolling restart proposed instead of rollback.",
        }

    def restart_deployment(self, namespace: str, deployment_name: str) -> Dict[str, Any]:
        """Performs a Kubernetes rolling restart by updating the pod template annotation."""
        self._validate_namespace(namespace)
        if not self.apps_v1:
            raise RuntimeError(f"Cannot execute restart: Kubernetes API unavailable ({self.init_error})")

        restarted_at = datetime.now(timezone.utc).isoformat()
        patch_body = {
            "spec": {
                "template": {
                    "metadata": {
                        "annotations": {
                            "kubectl.kubernetes.io/restartedAt": restarted_at,
                            "kubesentinel.ai/remediatedAt": restarted_at,
                        }
                    }
                }
            }
        }
        self.apps_v1.patch_namespaced_deployment(name=deployment_name, namespace=namespace, body=patch_body)
        return {
            "executed": True,
            "action": "restart_deployment",
            "namespace": namespace,
            "deployment": deployment_name,
            "restarted_at": restarted_at,
        }

    def execute_rollback(self, namespace: str, deployment_name: str, target_image: str) -> Dict[str, Any]:
        """Executes a guarded deployment container image rollback in Kubernetes."""
        self._validate_namespace(namespace)
        if not self.apps_v1:
            raise RuntimeError(f"Cannot execute rollback: Kubernetes API unavailable ({self.init_error})")
        if not target_image:
            raise ValueError("No previous target_image available for rollback")

        dep = self.apps_v1.read_namespaced_deployment(name=deployment_name, namespace=namespace)
        dep.spec.template.spec.containers[0].image = target_image
        self.apps_v1.patch_namespaced_deployment(name=deployment_name, namespace=namespace, body=dep)
        return {
            "executed": True,
            "action": "rollback_deployment",
            "namespace": namespace,
            "deployment": deployment_name,
            "image": target_image,
        }

    def scale_deployment(self, namespace: str, deployment_name: str, replicas: int) -> Dict[str, Any]:
        """Scales a Deployment within strict safety bounds."""
        self._validate_namespace(namespace)
        if replicas < 1 or replicas > settings.max_replicas_limit:
            raise ValueError(f"Replicas {replicas} outside safe bounds [1, {settings.max_replicas_limit}]")
        if not self.apps_v1:
            raise RuntimeError(f"Cannot execute scale: Kubernetes API unavailable ({self.init_error})")

        body = {"spec": {"replicas": replicas}}
        self.apps_v1.patch_namespaced_deployment_scale(name=deployment_name, namespace=namespace, body=body)
        return {
            "executed": True,
            "action": "scale_deployment",
            "namespace": namespace,
            "deployment": deployment_name,
            "replicas": replicas,
        }

    def wait_for_deployment_rollout(
        self,
        namespace: str,
        deployment_name: str,
        timeout_seconds: int = 90,
        poll_interval: float = 3.0,
    ) -> Dict[str, Any]:
        """Polls Deployment status until desired replicas are updated and ready (like kubectl rollout status)."""
        self._validate_namespace(namespace)
        if not self.apps_v1:
            return {"ready": False, "detail": f"Kubernetes API unavailable ({self.init_error})"}

        deadline = time.monotonic() + timeout_seconds
        last_status: Dict[str, Any] = {}
        while time.monotonic() <= deadline:
            status = self.get_deployment_status(namespace=namespace, deployment_name=deployment_name)
            last_status = status
            if not status.get("available"):
                return {"ready": False, "detail": f"Failed reading deployment status: {status.get('error')}"}

            desired = status["desired_replicas"]
            updated = status["updated_replicas"]
            ready = status["ready_replicas"]
            available = status["available_replicas"]
            gen_ok = status["observed_generation"] >= status["generation"]

            if desired > 0 and gen_ok and updated == desired and ready == desired and available == desired:
                return {
                    "ready": True,
                    "detail": f"Rollout complete: {ready}/{desired} replicas ready and updated in {namespace}/{deployment_name}",
                    "status": status,
                }
            time.sleep(poll_interval)

        return {
            "ready": False,
            "detail": (
                f"Rollout timed out after {timeout_seconds}s for {namespace}/{deployment_name}: "
                f"ready={last_status.get('ready_replicas', 0)}/{last_status.get('desired_replicas', 0)}, "
                f"updated={last_status.get('updated_replicas', 0)}"
            ),
            "status": last_status,
        }


k8s_toolkit = K8sToolkit()
