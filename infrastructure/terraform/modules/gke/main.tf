variable "project_id" {
  type = string
}

variable "region" {
  type    = string
  default = "asia-south2"
}

variable "zone" {
  type    = string
  default = "asia-south2-a"
}

variable "env" {
  type = string
}

variable "regional_cluster" {
  type        = bool
  default     = false
  description = "Use single-zone GKE in dev for cost control; regional in prod."
}

variable "network_id" {
  type = string
}

variable "subnet_id" {
  type = string
}

variable "node_service_account" {
  type = string
}

variable "machine_type" {
  type    = string
  default = "e2-standard-2"
}

variable "min_node_count" {
  type    = number
  default = 1
}

variable "max_node_count" {
  type    = number
  default = 3
}

variable "initial_node_count" {
  type    = number
  default = 1
}

variable "use_spot_vms" {
  type    = bool
  default = true
}

resource "google_container_cluster" "primary" {
  name                     = "kubesentinel-${var.env}-gke"
  project                  = var.project_id
  location                 = var.regional_cluster ? var.region : var.zone
  remove_default_node_pool = true
  initial_node_count       = 1
  network                  = var.network_id
  subnetwork               = var.subnet_id
  deletion_protection      = var.env == "prod" ? true : false

  ip_allocation_policy {
    cluster_secondary_range_name  = "gke-pods"
    services_secondary_range_name = "gke-services"
  }

  workload_identity_config {
    workload_pool = "${var.project_id}.svc.id.goog"
  }

  release_channel {
    channel = "REGULAR"
  }

  logging_config {
    enable_components = ["SYSTEM_COMPONENTS", "WORKLOADS"]
  }

  monitoring_config {
    enable_components = ["SYSTEM_COMPONENTS"]
    managed_prometheus {
      enabled = false # Self-hosted Prometheus + Grafana for portfolio depth & cost control
    }
  }
}

resource "google_container_node_pool" "primary_nodes" {
  name       = "kubesentinel-${var.env}-pool"
  project    = var.project_id
  location   = google_container_cluster.primary.location
  cluster    = google_container_cluster.primary.name
  node_count = var.initial_node_count

  autoscaling {
    min_node_count = var.min_node_count
    max_node_count = var.max_node_count
  }

  management {
    auto_repair  = true
    auto_upgrade = true
  }

  node_config {
    machine_type    = var.machine_type
    spot            = var.use_spot_vms
    disk_size_gb    = 40
    disk_type       = "pd-balanced"
    service_account = var.node_service_account
    tags            = ["gke-node"]

    oauth_scopes = [
      "https://www.googleapis.com/auth/cloud-platform"
    ]

    workload_metadata_config {
      mode = "GKE_METADATA"
    }
  }
}

output "cluster_name" {
  value = google_container_cluster.primary.name
}

output "cluster_endpoint" {
  value     = google_container_cluster.primary.endpoint
  sensitive = true
}
