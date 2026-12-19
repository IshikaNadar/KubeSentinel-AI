# KubeSentinel AI — Architecture Overview

## End-to-End Platform Architecture

```mermaid
flowchart LR
  Dev[Developer Git Push / PR] --> GHA[GitHub Actions CI/CD]
  GHA -->|Trivy Scan + Push| GAR[Google Artifact Registry]
  GHA -->|Update Kustomize Tag| GitOps[Git Repository]
  GitOps -->|Auto Sync| Argo[Argo CD Controller]
  Argo -->|Deploy| GKE[GKE Standard Cluster]

  subgraph GKE [Google Kubernetes Engine - asia-south2]
    FE[EJS Frontend & SRE War Room] --> US[User Service - Node.js]
    FE --> OS[Order Service - Node.js]
    OS --> IS[Inventory Service - FastAPI]
    US & OS & IS --> DB[(PostgreSQL / Cloud SQL)]
    US & OS & IS --> RD[(Redis / Memorystore)]
    Prom[Prometheus] -->|Scrape /metrics| FE & US & OS & IS
    Prom -->|Alert Rules| AM[Alertmanager]
    AM -->|Webhook| Agent[KubeSentinel AI Agent - LangGraph + Gemini]
    Agent -->|Read Pods/Logs/Events| GKEAPI[Kubernetes API]
    Agent -->|Human Approved Rollback/Scale| GKEAPI
  end

  Prom --> Graf[Grafana Dashboards]
  BQ[BigQuery Billing Export] --> Agent
```

## Design Principles
1. **Strict GitOps Ownership**: GitHub Actions builds, tests, scans with Trivy, and pushes images to Artifact Registry, then commits image tags to Git. **Argo CD** owns cluster reconciliation—CI never runs `kubectl apply` directly.
2. **Closed-Loop Verification**: After executing an approved rollback or scale operation, `RemediationExecutor` verifies pod readiness and HTTP `/healthz` before marking an incident `resolved`.
3. **Least-Privilege Separation**: Read-only cluster observation (`ClusterRole: kubesentinel-reader`) is separated from namespace-scoped remediation (`Role: kubesentinel-remediator`).
