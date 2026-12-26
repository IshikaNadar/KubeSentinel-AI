# KubeSentinel AI
### AI-Assisted Kubernetes SRE | GitOps | Observability | FinOps

**KubeSentinel AI** is a cloud-native Kubernetes operations and Site Reliability Engineering (SRE) platform built on Google Cloud Platform.

It combines a polyglot e-commerce microservices workload, Terraform-based infrastructure automation, GitOps delivery, Prometheus/Grafana observability, and an AI-assisted incident investigation system using LangGraph and Google Vertex AI integration.

The platform explores a fundamental SRE challenge:

**What if AI could help investigate Kubernetes incidents without having unrestricted access to modify running workloads?**

KubeSentinel AI approaches this through telemetry-driven incident investigation, remediation proposals, human approval controls, and operational auditability.

The development environment was deployed on Google Kubernetes Engine (GKE) and tested using live Kubernetes workloads, Prometheus metrics, Grafana dashboards, and incident investigation workflows.

> **Project Status:** Portfolio project. The development GKE infrastructure was destroyed after testing to avoid unnecessary cloud charges. Screenshots below document the deployed environment.

---

## Key Features

- **Infrastructure as Code:** Terraform provisioning of GKE Standard, custom VPC networking, IAM, Artifact Registry, and Spot worker nodes.
- **Microservices Architecture:** Node.js, Express, Python FastAPI, PostgreSQL, and Redis.
- **CI/CD:** GitHub Actions, Trivy security scanning, Google Cloud Build, and Artifact Registry.
- **GitOps:** Argo CD and Kubernetes Kustomize for declarative configuration and deployment-drift visibility.
- **Observability:** Prometheus, Grafana, Alertmanager, and Kubernetes workload metrics.
- **Incident Investigation:** Kubernetes telemetry, Prometheus metrics, deployment events, and operational evidence collection.
- **AI Integration:** LangGraph-based investigation workflow with Google Vertex AI integration and rule-based fallback.
- **Human-in-the-Loop:** Approval-gated Kubernetes remediation proposals.
- **Audit & FinOps:** Incident investigation records and resource optimization recommendations.
- **Infrastructure Cleanup:** Terraform-based teardown to manage development cloud costs.

---

## Technology Stack

| Category | Technologies |
|----------|-------------|
| Cloud | Google Cloud Platform |
| Orchestration | Kubernetes, GKE Standard |
| Infrastructure as Code | Terraform |
| Backend | Node.js, Express, Python FastAPI |
| Database & Cache | PostgreSQL, Redis |
| AI Integration | LangGraph, Google Vertex AI |
| CI/CD | GitHub Actions, Cloud Build, Trivy |
| Container Registry | Google Artifact Registry |
| GitOps | Argo CD, Kustomize |
| Monitoring | Prometheus, Grafana, kube-state-metrics |
| Alerting | Alertmanager |
| Cloud Networking | VPC, IAM |
| FinOps | Kubernetes resource utilization and cost recommendations |

---

## Architecture

The architecture combines application delivery, Kubernetes workloads, observability, and AI-assisted incident investigation.

```mermaid
flowchart TB
    Dev["Developer Push / PR"] --> CI["GitHub Actions / Cloud Build"]
    CI --> Scan["Build, Test & Trivy Scan"]
    Scan --> GAR["Artifact Registry"]

    GAR --> Git["GitHub / Kustomize Configuration"]
    Git --> Argo["Argo CD"]
    Argo -.->|"Desired State Comparison / Reconciliation"| GKE["GKE Standard"]

    subgraph Workload["Kubernetes Microservices"]
        FE["Frontend / SRE Control Plane"]
        US["User Service - Node.js"]
        OS["Order Service - Node.js"]
        IS["Inventory Service - FastAPI"]
        DB[("PostgreSQL")]
        RD[("Redis")]

        FE --> US
        FE --> OS
        FE --> IS
        OS --> IS
        US --> DB
        OS --> DB
        IS --> DB
        US --> RD
        OS --> RD
        IS --> RD
    end

    GKE --> Workload

    subgraph Observability["Observability & Incident Investigation"]
        Prom["Prometheus"]
        Graf["Grafana"]
        AM["Alertmanager"]
        Agent["LangGraph SRE Agent"]
        Approval["Human Approval Gate"]

        Prom --> Graf
        Prom --> AM
        AM --> Agent
        Agent --> Approval
    end

    Workload --> Prom
    Agent -->|"Telemetry / Kubernetes Evidence"| GKE
    Approval -.->|"Approved Remediation Path"| GKE
```

**Architecture note:** The diagram represents the implemented components and intended integration workflow. Successful end-to-end Argo CD synchronization and automated remediation recovery were not verified during the recorded demonstration.

The development deployment used in-cluster PostgreSQL and Redis. Cloud SQL, Memorystore, and BigQuery integrations are represented in the repository's broader architecture and configuration but are not claimed as verified components of the captured deployment.

---

# Project Demonstration & Screenshots

The following screenshots were captured during the development deployment on Google Kubernetes Engine.

They demonstrate incident investigation, application monitoring, and Kubernetes resource observability.

## 1. SRE Control Plane | Incident Investigation

The KubeSentinel AI SRE Control Plane brings together Kubernetes workload information, service dependencies, Prometheus metrics, and incident investigation records.

The captured incident demonstrates:

- **Incident:** High5xxErrorRate
- **Severity:** Critical
- **Affected Workload:** inventory-service
- **Investigation:** Kubernetes deployment and pod evidence, events, and Prometheus metrics
- **Diagnosis Source:** Rule-based fallback
- **Remediation Status:** Pending human approval

The configured Vertex AI model was unavailable during this test. The platform therefore displayed a rule-based assessment rather than a successfully generated Gemini diagnosis.

![KubeSentinel AI Incident Investigation](docs/screenshots/incident-responses.png)

---

## 2. Grafana | Application Observability

Prometheus and Grafana provide visibility into application behavior and service performance.

The dashboard includes:

- Application availability
- HTTP request rates
- HTTP 5xx error rates
- p95 request latency
- CPU utilization

These metrics help identify performance degradation and investigate application-level failures.

![Grafana Application Monitoring](docs/screenshots/grafanaitoring dashboard tracks:

- Memory utilization
- Container restarts
- CPU usage
- HPA desired versus current replicas
- Workload performance trends

These metrics provide operational evidence for understanding Kubernetes workload behavior and autoscaling.

docs/screenshots/grafana-2.png

---

## Microservices Workload

KubeSentinel AI includes a polyglot e-commerce application designed to provide a realistic workload for Kubernetes operations.

### Application Components

| Service | Technology | Responsibility |
|---------|------------|----------------|
| Frontend | EJS, Node.js | Storefront and SRE Control Plane |
| User Service | Node.js, Express | User management |
| Order Service | Node.js, Express | Order processing |
| Inventory Service | Python, FastAPI | Inventory operations |
| PostgreSQL | Relational Database | Persistent application data |
| Redis | In-memory Data Store | Caching |

The workload supports investigation of service dependencies, application errors, resource utilization, and operational incidents.

During the captured deployment, the inventory service encountered a database initialization issue because the expected PostgreSQL inventory table was missing.

Consequently, a successful end-to-end storefront purchase was not verified in that session.

---

## AI-Assisted Incident Investigation

The SRE control plane is designed to investigate Kubernetes incidents using operational telemetry.

### Investigation Workflow

1. Detect an incident or receive an alert.
2. Identify the affected Kubernetes workload.
3. Collect pod, deployment, and Kubernetes event information.
4. Retrieve relevant Prometheus metrics.
5. Generate an investigation assessment.
6. Present a proposed remediation.
7. Require human approval before execution.
8. Record the operational outcome.

The AI integration uses LangGraph and Google Vertex AI.

During the recorded deployment, the configured Vertex AI model returned a model-not-found error. The system displayed a rule-based fallback assessment.

### Human-in-the-Loop Remediation

The platform separates incident investigation from remediation execution.

Remediation proposals are designed to require explicit human approval before modifying Kubernetes workloads.

The captured demonstration verified the incident investigation interface and pending-approval state.

Successful execution of an approved remediation followed by verified workload recovery was not established in the recorded session.

---

## Observability Stack

KubeSentinel AI integrates:

- **Prometheus:** Application and Kubernetes metrics collection
- **Grafana:** Application health and resource monitoring dashboards
- **Alertmanager:** Alert routing and integration
- **kube-state-metrics:** Kubernetes object-state metrics

### Monitored Metrics

- Service availability
- HTTP request throughput
- HTTP 5xx errors
- p95 request latency
- CPU utilization
- Memory utilization
- Container restarts
- HPA replica behavior

The monitoring stack was deployed and populated dashboards with workload metrics during testing.

---

## GitOps with Argo CD

KubeSentinel AI integrates GitHub, Kubernetes Kustomize, and Argo CD.

The GitOps configuration is designed to:

1. Store Kubernetes deployment configuration in Git.
2. Manage environment-specific manifests using Kustomize.
3. Compare desired configuration with deployed Kubernetes resources.
4. Identify synchronization differences.
5. Support declarative reconciliation.

During testing, the Argo CD application displayed an **OutOfSync** status.

This demonstrated GitOps integration and visibility into configuration differences.

Full synchronization and automated reconciliation were not verified.

---

## Audit & FinOps

### Operational Audit

The Audit & Drift interface is designed to provide visibility into:

- Incident investigation records
- Remediation proposals
- Approval information
- Operational outcomes
- Deployment configuration information

### AI FinOps

The FinOps module focuses on Kubernetes resource optimization.

Its capabilities are designed around:

- CPU and memory utilization
- Resource requests and limits
- Rightsizing recommendations
- Cost-awareness for cloud workloads

Recommendations are not represented as verified financial savings without supporting billing measurements.

---

## Repository Structure

```text
KubeSentinel-AI/
├── .github/
│   └── workflows/
│       └── CI/CD and automation workflows
│
├── ai-agent/
│   ├── agents/
│   ├── tools/
│   ├── remediation/
│   ├── finops/
│   ├── tests/
│   └── main.py
│
├── applications/
│   ├── frontend/
│   ├── user-service/
│   ├── order-service/
│   └── inventory-service/
│
├── argocd/
│   └── Argo CD application configuration
│
├── infrastructure/
│   └── terraform/
│       ├── modules/
│       └── environments/
│           ├── dev/
│           └── prod/
│
├── kubernetes/
│   ├── base/
│   ├── overlays/
│   └── monitoring/
│
├── observability/
│   └── Prometheus, Grafana and Alertmanager configuration
│
├── scripts/
│   └── Deployment and operational scripts
│
├── docs/
│   ├── architecture/
│   ├── cost-analysis/
│   ├── incident-runbooks/
│   ├── screenshots/
│   │   ├── grafana-1.png
│   │   ├── grafana-2.png
│   │   └── incident-responses.png
│   └── security/
│
├── cloudbuild.yaml
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## Quick Start | Local Docker Compose

The repository includes Docker Compose configuration for running the application locally.

### 1. Configure Environment Variables

```bash
cp .env.example .env
```

Update the environment variables according to your local setup.

Do not commit credentials or populated `.env` files.

### 2. Start Containers

```bash
docker compose up --build
```

### 3. Access Local Interfaces

| Interface | URL |
|-----------|-----|
| SRE Control Plane & Storefront | http://localhost:3000 |
| AI FinOps | http://localhost:3000/finops |
| Audit & Drift | http://localhost:3000/audit |
| Prometheus | http://localhost:9090 |
| Alertmanager | http://localhost:9093 |
| Grafana | http://localhost:3030 |

The repository documents Grafana development credentials as `admin / kubesentinel`. Change these credentials before exposing Grafana outside a local development environment.

**Note:** Local Docker Compose functionality has not been independently verified as a fully healthy end-to-end deployment. Some integrations require additional configuration.

---

## GKE Cloud Deployment

The project includes Terraform and Cloud Build configurations for deployment on Google Cloud Platform.

### Prerequisites

- Google Cloud project with billing enabled
- Google Cloud CLI
- Terraform
- kubectl
- GKE authentication plugin
- Required IAM permissions

### 1. Authenticate with Google Cloud

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project YOUR_PROJECT_ID
```

### 2. Provision Infrastructure

```bash
cd infrastructure/terraform/environments/dev

terraform init
terraform plan -out=dev.tfplan
terraform apply dev.tfplan
```

### 3. Build Container Images

Return to the repository root:

```bash
gcloud builds submit \
  --config cloudbuild.yaml \
  --project YOUR_PROJECT_ID .
```

### 4. Connect to GKE

```bash
gcloud container clusters get-credentials \
  kubesentinel-dev-gke \
  --zone asia-south2-a \
  --project YOUR_PROJECT_ID
```

### 5. Deploy Kubernetes Workloads

```bash
kubectl create namespace dev \
  --dry-run=client -o yaml | kubectl apply -f -

kubectl apply -k kubernetes/overlays/dev
```

### 6. Verify Workloads

```bash
kubectl get pods -n dev
kubectl get deployments -n dev
kubectl get svc -n dev
```

### 7. Inspect Deployment Health

```bash
kubectl get events -n dev --sort-by=.lastTimestamp

kubectl logs -n dev deployment/inventory-service --tail=100
```

The deployment commands describe the development workflow. A successful fresh deployment depends on current configuration, database initialization, image availability, and cloud permissions.

---

## Demo Scenarios & Capabilities

The repository includes several scenarios for exploring Kubernetes SRE operations.

### 1. Incident Detection

Investigate workload failures using Kubernetes events, deployment information, pod status, and Prometheus metrics.

The recorded demonstration captured a critical High5xxErrorRate incident affecting inventory-service.

### 2. AI-Assisted Investigation

The LangGraph-based workflow integrates operational evidence collection with Google Vertex AI.

The recorded session demonstrated rule-based fallback when the configured Vertex AI model was unavailable.

### 3. Human-Approved Remediation

The platform presents bounded remediation proposals requiring human approval.

Successful remediation execution and recovery verification remain unverified in the recorded demonstration.

### 4. Traffic Spikes & HPA

The project includes workload fault-injection controls for latency, CPU spikes, and memory-related scenarios.

Grafana captured resource utilization and HPA replica behavior during testing.

### 5. GitOps & FinOps

Argo CD provides visibility into desired versus deployed Kubernetes configuration.

The FinOps interface presents resource optimization recommendations.

End-to-end GitOps reconciliation and measured cost savings were not verified.

---

## GCP Cost Guardrails & Cleanup

The development environment was created using Google Cloud trial resources.

Terraform configurations include infrastructure provisioning and cost-awareness considerations.

**Important:** Google Cloud budget alerts are notifications, not guaranteed hard spending limits.

GKE, Compute Engine, networking, storage, and other cloud resources may incur charges.

### Infrastructure Teardown

After completing the demonstration, Terraform was used to destroy the development infrastructure.

The final destroy operation reported:

**Destroy complete! Resources: 22 destroyed.**

Subsequent verification showed:

- Empty Terraform state
- No remaining GKE clusters
- No Compute Engine instances
- No persistent disks
- No reserved addresses
- No forwarding rules
- No Artifact Registry repositories

These checks covered the queried resources in the development project.

The previously used external application endpoints are no longer active deployment URLs.

---

## Testing Results & Known Limitations

### Successfully Demonstrated

- Terraform-based GKE infrastructure provisioning
- Containerized Kubernetes workload deployment
- Prometheus metrics collection
- Grafana monitoring dashboards
- Critical incident detection
- Kubernetes and Prometheus evidence collection
- Rule-based investigation fallback
- Human-approval workflow interface
- Argo CD integration and synchronization-state visibility
- Terraform infrastructure cleanup

### Known Limitations

| Component | Observation |
|-----------|-------------|
| Inventory Service | PostgreSQL inventory table was missing during testing |
| Storefront | Successful end-to-end purchase was not verified |
| Vertex AI | Configured model returned a model-not-found error |
| Incident Investigation | Rule-based fallback was displayed |
| Argo CD | Application remained OutOfSync |
| Remediation | Approved execution and recovery verification were not established |
| FinOps | Actual financial savings were not independently measured |

These limitations distinguish implemented functionality from successfully verified end-to-end behavior.

---

## What I Learned

Building KubeSentinel AI strengthened my practical understanding of:

- Terraform infrastructure provisioning
- Google Kubernetes Engine
- Kubernetes microservices and networking
- CI/CD and container image delivery
- Prometheus and Grafana observability
- Kubernetes incident investigation
- GitOps integration with Argo CD
- AI integration and fallback handling
- Human-in-the-loop operational design
- Cloud cost management and infrastructure cleanup

The project also highlighted real-world engineering challenges involving database initialization, AI model availability, Kubernetes service dependencies, and GitOps reconciliation.

---

## Author

**Ishika Nadar**

B.Tech Computer Science | AI/ML

Interested in Cloud Engineering, DevOps, Site Reliability Engineering, Platform Engineering, and AI-assisted cloud operations.

**GitHub:** [IshikaNadar](https://github.com/IshikaNadar)

---

**KubeSentinel AI is a portfolio and learning project. The source code, infrastructure definitions, configuration, and demonstration screenshots are preserved in this repository.**
