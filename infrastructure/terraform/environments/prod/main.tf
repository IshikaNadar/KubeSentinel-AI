terraform {
  required_version = ">= 1.6.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

module "iam" {
  source     = "../../modules/iam"
  project_id = var.project_id
  env        = "prod"
}

module "network" {
  source           = "../../modules/network"
  project_id       = var.project_id
  region           = var.region
  env              = "prod"
  subnet_cidr      = "10.110.0.0/20"
  pods_cidr        = "10.120.0.0/16"
  services_cidr    = "10.130.0.0/20"
  enable_cloud_nat = var.enable_cloud_nat
  depends_on       = [module.iam]
}

module "registry" {
  source     = "../../modules/registry"
  project_id = var.project_id
  region     = var.region
  env        = "prod"
  depends_on = [module.iam]
}

module "gke" {
  source               = "../../modules/gke"
  project_id           = var.project_id
  region               = var.region
  zone                 = var.zone
  env                  = "prod"
  regional_cluster     = var.regional_cluster
  network_id           = module.network.vpc_id
  subnet_id            = module.network.subnet_id
  node_service_account = module.iam.gke_node_sa_email
  machine_type         = var.machine_type
  initial_node_count   = 3
  min_node_count       = 3
  max_node_count       = 6
  use_spot_vms         = false
}

module "data" {
  source               = "../../modules/data"
  project_id           = var.project_id
  region               = var.region
  env                  = "prod"
  vpc_id               = module.network.vpc_id
  enable_managed_data  = var.enable_managed_data
  db_tier              = "db-custom-2-4096"
  db_availability_type = "REGIONAL"
  db_password          = var.db_password
}

module "messaging" {
  source             = "../../modules/messaging"
  project_id         = var.project_id
  region             = var.region
  env                = "prod"
  billing_account_id = var.billing_account_id
  monthly_budget_inr = 28000
}
