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

variable "regional_cluster" {
  type    = bool
  default = false
}

variable "machine_type" {
  type    = string
  default = "e2-standard-4"
}

variable "enable_cloud_nat" {
  type    = bool
  default = true
}

variable "enable_managed_data" {
  type    = bool
  default = true
}

variable "db_password" {
  type      = string
  sensitive = true
  default   = "ChangeMeBeforeApply2026!"
}

variable "billing_account_id" {
  type    = string
  default = ""
}
