output "gke_cluster_name" {
  value = module.gke.cluster_name
}

output "artifact_registry_url" {
  value = module.registry.repository_url
}

output "ai_agent_service_account" {
  value = module.iam.ai_agent_sa_email
}
