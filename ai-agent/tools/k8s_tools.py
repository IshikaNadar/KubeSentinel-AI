"""Kubernetes inspection and controlled remediation tools for KubeSentinel AI."""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from config import settings

logger = logging.getLogger("kubesentinel.k8s_tools")


class K8sToolkit:
    """Wraps Kubernetes CoreV1 and AppsV1 APIs with namespace allowlists and safe fallback."""

    def __init__(self) -> None:
        self.in_cluster = False
        self.core_v1 = None
        self.apps_v1 = None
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
            logger.info("Kubernetes client initialized (in_cluster=%s)", self.in_cluster)
        except Exception as exc:
            logger.info("Running K8sToolkit in simulation/local mode: %s", exc)
            self.core_v1 = None
            self.apps_v1 = None

    def _validate_namespace(self, namespace: str) -> None:
        if namespace not in settings.allowed_namespaces:
            raise PermissionError(
                f"Namespace '{namespace}' is outside ALLOWED_NAMESPACES {sorted(settings.allowed_namespaces)}"
            )

    def get_pod_status(self, namespace: str = "prod", label_selector: str = "") -> Dict[str, Any]:
        """Retrieves pod phases, readiness, restart counts, and termination reasons."""
        self._validate_namespace(namespace)
        if self.core_v1:
            pods = self.core_v1.list_namespaced_pod(namespace=namespace, label_selector=label_selector)
            items = []
            for p in pods.items:
                statuses = p.status.container_statuses or []
                restarts = sum(cs.restart_count for cs in statuses)
                waiting_reasons = [
                    cs.state.waiting.reason for cs in statuses if cs.state and cs.state.waiting
                ]
                terminated_reasons = [
                    cs.last_state.terminated.reason
                    for cs in statuses
                    if cs.last_state and cs.last_state.terminated
                ]
                items.append({
                    "name": p.metadata.name,
                    "phase": p.status.phase,
                    "ready": all(cs.ready for cs in statuses) if statuses else False,
                    "restarts": restarts,
                    "waiting_reasons": waiting_reasons,
                    "terminated_reasons": terminated_reasons,
                })
            return {"mode": "kubernetes", "namespace": namespace, "pods": items}

        return {
            "mode": "simulation",
            "namespace": namespace,
            "pods": [
                {
                    "name": f"{label_selector.split('=')[-1] or 'inventory-service'}-7f9b8c-x4k2",
                    "phase": "Running",
                    "ready": False,
                    "restarts": 6,
                    "waiting_reasons": ["CrashLoopBackOff"],
                    "terminated_reasons": ["Error"],
                }
            ],
        }

    def get_pod_logs(self, namespace: str = "prod", pod_name: str = "", tail_lines: int = 80) -> Dict[str, Any]:
        """Fetches recent container logs (and previous crashed container logs if available)."""
        self._validate_namespace(namespace)
        if self.core_v1 and pod_name:
            try:
                logs = self.core_v1.read_namespaced_pod_log(
                    name=pod_name,
                    namespace=namespace,
                    tail_lines=tail_lines,
                    previous=True,
                )
            except Exception:
                logs = self.core_v1.read_namespaced_pod_log(
                    name=pod_name,
                    namespace=namespace,
                    tail_lines=tail_lines,
                )
            return {"mode": "kubernetes", "pod": pod_name, "logs": logs}

        return {
            "mode": "simulation",
            "pod": pod_name or "inventory-service-7f9b8c-x4k2",
            "logs": (
                '{"level":"info","service":"inventory-service","message":"Starting FastAPI worker"}\n'
                '{"level":"error","service":"inventory-service","message":"psycopg2.OperationalError: '
                'could not translate host name postgres-bad-host to address"}\n'
                '{"level":"critical","service":"inventory-service","message":"FATAL: Unhandled startup exception, exiting(1)"}'
            ),
        }

    def get_k8s_events(self, namespace: str = "prod", workload: str = "") -> Dict[str, Any]:
        """Inspects warning and normal Kubernetes events in the target namespace."""
        self._validate_namespace(namespace)
        if self.core_v1:
            events = self.core_v1.list_namespaced_event(namespace=namespace)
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
                    "count": ev.count,
                })
            return {"mode": "kubernetes", "namespace": namespace, "events": filtered[-20:]}

        return {
            "mode": "simulation",
            "namespace": namespace,
            "events": [
                {
                    "type": "Warning",
                    "reason": "BackOff",
                    "object": f"{workload or 'inventory-service'}-7f9b8c-x4k2",
                    "message": "Back-off restarting failed container inventory-service in pod",
                    "count": 6,
                },
                {
                    "type": "Normal",
                    "reason": "ScalingReplicaSet",
                    "object": workload or "inventory-service",
                    "message": "Scaled up replica set inventory-service-7f9b8c to 2 from 1",
                    "count": 1,
                },
            ],
        }

    def get_deployment_history(self, namespace: str = "prod", deployment_name: str = "inventory-service") -> Dict[str, Any]:
        """Checks recent ReplicaSet revisions and image tags for a Deployment."""
        self._validate_namespace(namespace)
        if self.apps_v1:
            dep = self.apps_v1.read_namespaced_deployment(name=deployment_name, namespace=namespace)
            rs_list = self.apps_v1.list_namespaced_replica_set(namespace=namespace)
            revisions = []
            for rs in rs_list.items:
                owners = rs.metadata.owner_references or []
                if any(o.name == deployment_name for o in owners):
                    rev = (rs.metadata.annotations or {}).get("deployment.kubernetes.io/revision", "0")
                    img = rs.spec.template.spec.containers[0].image
                    revisions.append({"revision": int(rev), "replica_set": rs.metadata.name, "image": img})
            revisions.sort(key=lambda r: r["revision"], reverse=True)
            return {
                "mode": "kubernetes",
                "deployment": deployment_name,
                "current_replicas": dep.spec.replicas,
                "revisions": revisions[:5],
            }

        return {
            "mode": "simulation",
            "deployment": deployment_name,
            "current_replicas": 2,
            "revisions": [
                {"revision": 14, "replica_set": f"{deployment_name}-7f9b8c", "image": f"asia-south2-docker.pkg.dev/kubesentinel/{deployment_name}:v1.2.1-badcfg"},
                {"revision": 13, "replica_set": f"{deployment_name}-6a4d12", "image": f"asia-south2-docker.pkg.dev/kubesentinel/{deployment_name}:v1.2.0"},
            ],
        }

    def propose_rollback(self, namespace: str = "prod", deployment_name: str = "inventory-service") -> Dict[str, Any]:
        """Identifies the last healthy ReplicaSet revision and builds a rollback plan."""
        history = self.get_deployment_history(namespace=namespace, deployment_name=deployment_name)
        revisions = history.get("revisions", [])
        target_rev = revisions[1] if len(revisions) > 1 else {"revision": 1, "image": "previous-stable"}
        return {
            "action": "rollback_deployment",
            "namespace": namespace,
            "deployment": deployment_name,
            "target_revision": target_rev["revision"],
            "target_image": target_rev["image"],
        }

    def execute_rollback(self, namespace: str, deployment_name: str, target_image: str) -> Dict[str, Any]:
        """Executes a guarded deployment image rollback in Kubernetes (after human approval)."""
        self._validate_namespace(namespace)
        if self.apps_v1:
            dep = self.apps_v1.read_namespaced_deployment(name=deployment_name, namespace=namespace)
            dep.spec.template.spec.containers[0].image = target_image
            self.apps_v1.patch_namespaced_deployment(name=deployment_name, namespace=namespace, body=dep)
            return {"executed": True, "mode": "kubernetes", "deployment": deployment_name, "image": target_image}

        return {"executed": True, "mode": "simulation", "deployment": deployment_name, "image": target_image}

    def scale_deployment(self, namespace: str, deployment_name: str, replicas: int) -> Dict[str, Any]:
        """Scales a Deployment within strict safety bounds."""
        self._validate_namespace(namespace)
        if replicas < 1 or replicas > settings.max_replicas_limit:
            raise ValueError(f"Replicas {replicas} outside safe bounds [1, {settings.max_replicas_limit}]")

        if self.apps_v1:
            body = {"spec": {"replicas": replicas}}
            self.apps_v1.patch_namespaced_deployment_scale(name=deployment_name, namespace=namespace, body=body)
            return {"executed": True, "mode": "kubernetes", "deployment": deployment_name, "replicas": replicas}

        return {"executed": True, "mode": "simulation", "deployment": deployment_name, "replicas": replicas}


k8s_toolkit = K8sToolkit()
