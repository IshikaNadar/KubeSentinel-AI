variable "project_id" {
  type = string
}

variable "region" {
  type    = string
  default = "asia-south2"
}

variable "env" {
  type = string
}

variable "billing_account_id" {
  type    = string
  default = ""
}

variable "monthly_budget_inr" {
  type    = number
  default = 28000
}

resource "google_pubsub_topic" "incidents" {
  name    = "kubesentinel-${var.env}-incidents"
  project = var.project_id
}

resource "google_pubsub_subscription" "incidents_sub" {
  name    = "kubesentinel-${var.env}-incidents-sub"
  project = var.project_id
  topic   = google_pubsub_topic.incidents.name

  ack_deadline_seconds       = 30
  message_retention_duration = "86400s"
}

resource "google_bigquery_dataset" "finops_billing" {
  dataset_id                 = "kubesentinel_${var.env}_finops"
  project                    = var.project_id
  location                   = var.region
  description                = "FinOps billing & K8s utilization analytics dataset"
  delete_contents_on_destroy = var.env != "prod"
}

resource "google_billing_budget" "project_budget" {
  count           = var.billing_account_id != "" ? 1 : 0
  billing_account = var.billing_account_id
  display_name    = "KubeSentinel-${var.env}-INR-${var.monthly_budget_inr}-Guardrail"

  budget_filter {
    projects = ["projects/${var.project_id}"]
  }

  amount {
    specified_amount {
      currency_code = "INR"
      units         = tostring(var.monthly_budget_inr)
    }
  }

  threshold_rules {
    threshold_percent = 0.5
  }
  threshold_rules {
    threshold_percent = 0.8
  }
  threshold_rules {
    threshold_percent = 0.95
  }
}
