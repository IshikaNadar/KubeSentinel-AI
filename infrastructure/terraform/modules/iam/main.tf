variable "project_id" {
  type = string
}

variable "env" {
  type = string
}

locals {
  required_apis = [
    "container.googleapis.com",
    "compute.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "iam.googleapis.com",
    "aiplatform.googleapis.com",
    "pubsub.googleapis.com",
    "bigquery.googleapis.com",
    "sqladmin.googleapis.com",
    "redis.googleapis.com",
    "servicenetworking.googleapis.com",
    "billingbudgets.googleapis.com",
  ]
}

resource "google_project_service" "apis" {
  for_each           = toset(local.required_apis)
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# Least-privilege Service Account for GKE worker nodes
resource "google_service_account" "gke_nodes" {
  account_id   = "ks-${var.env}-gke-nodes"
  project      = var.project_id
  display_name = "KubeSentinel ${var.env} GKE Node SA"
  depends_on   = [google_project_service.apis]
}

resource "google_project_iam_member" "gke_node_roles" {
  for_each = toset([
    "roles/logging.logWriter",
    "roles/monitoring.metricWriter",
    "roles/artifactregistry.reader",
  ])
  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.gke_nodes.email}"
}

# Least-privilege Service Account for AI SRE Agent (Vertex AI + BigQuery Read-Only + Pub/Sub)
resource "google_service_account" "ai_agent" {
  account_id   = "ks-${var.env}-ai-agent"
  project      = var.project_id
  display_name = "KubeSentinel ${var.env} AI SRE Agent SA"
  depends_on   = [google_project_service.apis]
}

resource "google_project_iam_member" "ai_agent_roles" {
  for_each = toset([
    "roles/aiplatform.user",
    "roles/bigquery.dataViewer",
    "roles/bigquery.jobUser",
    "roles/pubsub.publisher",
  ])
  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.ai_agent.email}"
}

# Workload Identity binding for AI Agent KSA -> GCP SA (matches dev/prod namespace)
resource "google_service_account_iam_member" "ai_agent_wi" {
  service_account_id = google_service_account.ai_agent.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "serviceAccount:${var.project_id}.svc.id.goog[${var.env}/kubesentinel-agent-sa]"
}

output "gke_node_sa_email" {
  value = google_service_account.gke_nodes.email
}

output "ai_agent_sa_email" {
  value = google_service_account.ai_agent.email
}
