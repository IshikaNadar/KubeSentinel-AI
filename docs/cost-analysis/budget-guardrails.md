# FinOps & ₹28,000 GCP Budget Guardrails (Delhi `asia-south2`)

## Budget Ceiling & Allocation Strategy
| Component | Allocation (INR) | Guardrail Controls |
|---|---:|---|
| Main GCP Infrastructure (GKE) | ₹15,000 | Develop locally with Docker Compose/Kind; provision GKE Standard only for cloud integration & demos; use Spot VMs in `dev`. |
| Managed Database & Caching | ₹3,000 | `enable_managed_data = false` in `dev` (uses in-cluster PostgreSQL/Redis); enable Cloud SQL + Memorystore only during `prod` demos. |
| AI & Observability | ₹2,000 | Gemini Flash (`gemini-2.0-flash`) with `GEMINI_MAX_OUTPUT_TOKENS=1024`; self-hosted Prometheus/Grafana (`managed_prometheus = false`). |
| Network & Storage Reserve | ₹2,000 | `enable_cloud_nat = false` in `dev`; Artifact Registry cleanup policy keeps last 10 tags. |
| Emergency Reserve | ₹6,000 | Buffer for load testing and unexpected egress. |
| **Total Ceiling** | **₹28,000** | Enforced via `google_billing_budget` alerts at **50%, 80%, 95%**. |

## Critical Expiry & Teardown Note
Because the GCP trial balance expires on **December 27, 2026**, do not leave long-running regional GKE clusters, Cloud SQL HA instances, or Cloud NAT gateways idle overnight. Always run:
```bash
terraform destroy -var="project_id=<YOUR_PROJECT_ID>"
```
immediately after completing live cloud testing or demo recording.
