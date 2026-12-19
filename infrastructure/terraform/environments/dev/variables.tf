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

variable "enable_managed_data" {
  type    = bool
  default = false
}

variable "billing_account_id" {
  type    = string
  default = ""
}
