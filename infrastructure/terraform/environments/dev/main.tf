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
  env        = "dev"
}

module "network" {
  source           = "../../modules/network"
  project_id       = var.project_id
  region           = var.region
  env              = "dev"
  enable_cloud_nat = false
  depends_on       = [module.iam]
}

module "registry" {
  source     = "../../modules/registry"
  project_id = var.project_id
  region     = var.region
  env        = "dev"
  depends_on = [module.iam]
}

module "gke" {
  source               = "../../modules/gke"
  project_id           = var.project_id
  region               = var.region
  zone                 = var.zone
  env                  = "dev"
  regional_cluster     = false
  network_id           = module.network.vpc_id
  subnet_id            = module.network.subnet_id
  node_service_account = module.iam.gke_node_sa_email
  machine_type         = "e2-standard-2"
  initial_node_count   = 2
  min_node_count       = 1
  max_node_count       = 3
  use_spot_vms         = true
}

module "data" {
  source               = "../../modules/data"
  project_id           = var.project_id
  region               = var.region
  env                  = "dev"
  vpc_id               = module.network.vpc_id
  enable_managed_data  = var.enable_managed_data
  db_tier              = "db-f1-micro"
  db_availability_type = "ZONAL"
}

module "messaging" {
  source             = "../../modules/messaging"
  project_id         = var.project_id
  region             = var.region
  env                = "dev"
  billing_account_id = var.billing_account_id
  monthly_budget_inr = 28000
}
