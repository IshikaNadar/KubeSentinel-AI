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

resource "google_artifact_registry_repository" "containers" {
  project       = var.project_id
  location      = var.region
  repository_id = "kubesentinel-${var.env}"
  description   = "Docker container images for KubeSentinel AI microservices and agent"
  format        = "DOCKER"

  cleanup_policies {
    id     = "keep-recent-images"
    action = "KEEP"
    most_recent_versions {
      keep_count = 10
    }
  }
}

output "repository_url" {
  value = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.containers.repository_id}"
}
