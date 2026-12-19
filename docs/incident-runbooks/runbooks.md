# KubeSentinel AI — Incident Runbooks

## 1. CrashLoopBackOff
- **Trigger**: `kube_pod_container_status_waiting_reason{reason="CrashLoopBackOff"} == 1`
- **Automated Investigation**:
  1. `get_pod_status` checks restart count and waiting state.
  2. `get_pod_logs(previous=True)` extracts crash stack traces.
  3. `get_deployment_history` + `analyze_git_diff` identify recent configuration/image changes.
- **Remediation**: Propose `rollback_deployment` to previous healthy ReplicaSet revision; require human approval; verify `/readyz` returns HTTP 200.

## 2. OOMKilled
- **Trigger**: `kube_pod_container_status_last_terminated_reason{reason="OOMKilled"} == 1`
- **Remediation**: Rollback memory-leaking revision or open GitHub PR increasing container `resources.limits.memory`.

## 3. High API Latency / CPU Spike
- **Trigger**: `histogram_quantile(0.95, ...) > 1.0s` or CPU > 85% limit.
- **Remediation**: Verify HPA scaling (`inventory-service-hpa`) and scale deployment safely within `MAX_REPLICAS_LIMIT`.

## 4. Terraform Configuration Drift
- **Trigger**: Scheduled `.github/workflows/terraform.yml` returns exit code `2` on `terraform plan -detailed-exitcode`.
- **Remediation**: Inspect plan diff, block silent overwrites, and reconcile via reviewed PR.
