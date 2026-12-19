# Security & AI Safety Model

1. **No Unrestricted Shell Access**: The AI agent executes only typed Python tools (`get_pod_status`, `get_pod_logs`, `get_k8s_events`, `get_prometheus_metrics`, `get_deployment_history`, `analyze_git_diff`, `propose_rollback`, `scale_deployment`, `create_github_pr`).
2. **Human-in-the-Loop Approval Gate**: `REMEDIATION_REQUIRE_APPROVAL=true` ensures no Pod restart, Deployment rollback, or Replica scaling executes without explicit operator approval in the SRE War Room.
3. **Namespace & Scale Bounds**: `ALLOWED_NAMESPACES` restricts mutations to `dev,prod` (never `kube-system` or `argocd`), and `MAX_REPLICAS_LIMIT` prevents runaway scaling.
4. **Secret Isolation**: GitHub tokens and GCP credentials stay inside environment/Workload Identity bindings (`kubernetes/base/rbac.yaml` & `infrastructure/terraform/modules/iam`) and are never injected into LLM prompts.
5. **Immutable Audit Trail**: Every investigation, approval, rejection, and post-action verification result is logged with timestamp and actor.
