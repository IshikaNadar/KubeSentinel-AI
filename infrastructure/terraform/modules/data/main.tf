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

variable "vpc_id" {
  type = string
}

variable "enable_managed_data" {
  type        = bool
  default     = false
  description = "Gate Cloud SQL + Memorystore creation so dev can run in-cluster Postgres/Redis until live demo."
}

variable "db_tier" {
  type    = string
  default = "db-f1-micro"
}

variable "db_availability_type" {
  type    = string
  default = "ZONAL"
}

variable "db_password" {
  type      = string
  sensitive = true
  default   = "ChangeMeBeforeApply2026!"
}

resource "google_compute_global_address" "private_ip_alloc" {
  count         = var.enable_managed_data ? 1 : 0
  name          = "kubesentinel-${var.env}-psa-range"
  project       = var.project_id
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 16
  network       = var.vpc_id
}

resource "google_service_networking_connection" "private_vpc_connection" {
  count                   = var.enable_managed_data ? 1 : 0
  network                 = var.vpc_id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.private_ip_alloc[0].name]
}

resource "google_sql_database_instance" "postgres" {
  count               = var.enable_managed_data ? 1 : 0
  name                = "kubesentinel-${var.env}-pg"
  project             = var.project_id
  region              = var.region
  database_version    = "POSTGRES_16"
  deletion_protection = false

  depends_on = [google_service_networking_connection.private_vpc_connection]

  settings {
    tier              = var.db_tier
    availability_type = var.db_availability_type
    disk_size         = 10
    disk_type         = "PD_SSD"

    ip_configuration {
      ipv4_enabled    = false
      private_network = var.vpc_id
    }

    backup_configuration {
      enabled = var.env == "prod" ? true : false
    }
  }
}

resource "google_sql_database" "app_db" {
  count    = var.enable_managed_data ? 1 : 0
  name     = "kubesentinel"
  project  = var.project_id
  instance = google_sql_database_instance.postgres[0].name
}

resource "google_sql_user" "app_user" {
  count    = var.enable_managed_data ? 1 : 0
  name     = "kubesentinel"
  project  = var.project_id
  instance = google_sql_database_instance.postgres[0].name
  password = var.db_password
}

resource "google_redis_instance" "cache" {
  count              = var.enable_managed_data ? 1 : 0
  name               = "kubesentinel-${var.env}-redis"
  project            = var.project_id
  region             = var.region
  tier               = "BASIC"
  memory_size_gb     = 1
  authorized_network = var.vpc_id
  redis_version      = "REDIS_7_0"
}

resource "google_storage_bucket" "artifacts_backup" {
  name                        = "${var.project_id}-kubesentinel-${var.env}-artifacts"
  project                     = var.project_id
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = var.env != "prod"
}
