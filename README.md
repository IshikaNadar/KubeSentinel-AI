# KubeSentinel AI — Autonomous Kubernetes SRE, GitOps & FinOps Platform

**KubeSentinel AI** is an autonomous AI Site Reliability Engineering (SRE) and Kubernetes Platform Engineering system. It combines a polyglot e-commerce microservices workload, GitOps delivery (GitHub Actions + Trivy + Artifact Registry + Argo CD), full Prometheus/Grafana/Alertmanager observability, a **LangGraph + Gemini (Vertex AI)** incident investigation & remediation agent, **AI FinOps** cost intelligence, and **Terraform** GCP infrastructure automation.

---

## Architecture

```mermaid
flowchart TB
  Dev[Developer Push / PR] --> CI[GitHub Actions: Test + Build + Trivy Scan]
  CI -->|Push Image| GAR[Google Artifact Registry]
  CI -->|Bump Tag in Git| Git[Kustomize Overlays]
  Git -->|Reconcile| Argo[Argo CD GitOps]
  Argo -->|Sync| GKE[GKE Standard - dev / prod]

  subgraph Workload [Production-Style E-Commerce Workload]
    FE[frontend - EJS War Room & Storefront :3000]
    US[user-service - Node.js + Express :3001]
    OS[order-service - Node.js + Express :3002]
    IS[inventory-service - Python + FastAPI :8001]
    DB[(PostgreSQL / Cloud SQL)]
    RD[(Redis / Memorystore)]
    FE --> US & OS & IS
    OS --> IS
    US & OS & IS --> DB & RD
  end

  subgraph Observability & AI SRE
    Prom[Prometheus] --> Graf[Grafana]
    Prom --> AM[Alertmanager]
    AM -->|Webhook| Agent[KubeSentinel AI Agent - LangGraph + Gemini :8000]
    Agent -->|Read-Only + Approved Rollback/Scale| GKE
    BQ[BigQuery Billing Export] --> Agent
  end
```

---

## Repository Structure

```text
kubesentinel-ai/
├── applications/
│   ├── frontend/              # EJS Storefront + KubeSentinel SRE Control Plane UI
│   ├── user-service/          # Node.js + Express + PostgreSQL + Redis + /metrics
│   ├── order-service/         # Node.js + Express + Chaos Fault Injection + /metrics
│   └── inventory-service/     # Python + FastAPI + PostgreSQL + Redis + Chaos Endpoints
├── ai-agent/
│   ├── agents/                # LangGraph SRE workflow (collect_telemetry -> diagnose_and_propose)
│   ├── tools/                 # K8s API, PromQL, GitHub Diff/PR tools
│   ├── remediation/           # Human-approval gate, post-action HTTP/pod verification, audit log
│   ├── finops/                # BigQuery billing + K8s request-vs-usage rightsizer
│   ├── tests/                 # Pytest integration tests
│   └── main.py                # FastAPI Alertmanager webhook & control plane API
├── infrastructure/terraform/
│   ├── modules/               # network, gke, data, registry, iam, messaging (budget alerts)
│   ├── environments/dev/      # Cost-guarded single-zone Spot GKE (asia-south2)
│   └── environments/prod/     # 3-node autoscaling GKE + Cloud SQL + Memorystore Redis
├── kubernetes/
│   ├── base/                  # Deployments, Services, HPAs, least-privilege RBAC
│   ├── overlays/dev & prod/   # Kustomize environment overlays
│   └── monitoring/            # PrometheusRule alerts (CrashLoopBackOff, OOMKilled, HighCPU, etc.)
├── argocd/                    # Argo CD AppProject + dev & prod Applications
├── observability/             # Prometheus, Alertmanager, Grafana provisioned dashboards
├── .github/workflows/         # CI/CD (Trivy + GAR + GitOps bump) & Terraform drift detection
├── scripts/                   # Live demo trigger CLI (5 recruiter demo scenarios)
└── docs/                      # Architecture, Runbooks, Cost Guardrails, Security Model
```

---

## Quick Start (Local Docker Compose — ₹0 Cloud Cost)

1. Copy environment variables:
   ```bash
   cp .env.example .env
   ```
2. Start the entire 10-container stack (PostgreSQL, Redis, 4 microservices, AI SRE Agent, Prometheus, Alertmanager, Grafana):
   ```bash
   docker compose up --build
   ```
3. Open the interfaces:
   - **KubeSentinel SRE Control Plane & Storefront:** http://localhost:3000
   - **AI FinOps Console:** http://localhost:3000/finops
   - **Audit & Drift Log:** http://localhost:3000/audit
   - **Prometheus:** http://localhost:9090
   - **Alertmanager:** http://localhost:9093
   - **Grafana (`admin` / `kubesentinel`):** http://localhost:3030

---

## Five Live Demonstrations

Use the Control Plane UI (`http://localhost:3000`) or run `python scripts/simulate_demos.py`:

1. **Self-Healing Application (`self-healing`)**: Simulates `CrashLoopBackOff`, runs LangGraph telemetry collection (`get_pod_logs`, `get_k8s_events`, `analyze_git_diff`), proposes a rollback with confidence score & evidence, waits for human approval, executes rollback, and verifies `/healthz`.
2. **AI Incident Investigation (`oom` / `latency`)**: Investigates `OOMKilled` or `HighAPILatency` using Prometheus metrics and Kubernetes events to pinpoint root cause.
3. **GitOps Rollback (`argocd/`)**: GitHub Actions updates `kubernetes/overlays/prod/kustomization.yaml` without direct `kubectl` access; Argo CD synchronizes or rolls back the cluster declaratively.
4. **Traffic Spike & HPA (`load-hpa`)**: Triggers a CPU spike on `inventory-service`, driving `inventory-service-hpa` replica scaling and Grafana CPU charts.
5. **AI FinOps & Infrastructure Drift (`finops`)**: Inspects K8s CPU/memory requests vs actual usage and BigQuery billing data to generate rightsizing Terraform/YAML patches under the **₹28,000** GCP budget guardrail.

---

## GKE Cloud Deployment (No Local Docker Required)

The project is pre-configured for GCP Project `gen-lang-client-0162269536` (`asia-south2` Delhi):

- **Terraform Dev Environment:** [infrastructure/terraform/environments/dev](file:///C:/Users/A1HE1BPY/Documents/KubeSentinel%20AI/infrastructure/terraform/environments/dev/main.tf)
- **Cloud Build Image Pipeline:** [cloudbuild.yaml](file:///C:/Users/A1HE1BPY/Documents/KubeSentinel%20AI/cloudbuild.yaml)
- **One-Shot Deploy Script:** [scripts/deploy-gke.ps1](file:///C:/Users/A1HE1BPY/Documents/KubeSentinel%20AI/scripts/deploy-gke.ps1)
- **Teardown Script:** [scripts/destroy-gke.ps1](file:///C:/Users/A1HE1BPY/Documents/KubeSentinel%20AI/scripts/destroy-gke.ps1)

## GCP Deployment & Cost Guardrails (`asia-south2`)

See [Budget Guardrails](docs/cost-analysis/budget-guardrails.md) and [Security Model](docs/security/security-model.md) before running `terraform apply` in `infrastructure/terraform/environments/dev` or `prod`. Always run `terraform destroy` immediately after cloud demos to protect your trial credit balance.
