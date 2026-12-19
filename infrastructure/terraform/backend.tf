# Remote state backend configuration for KubeSentinel AI
# Initialize with:
#   terraform init -backend-config="bucket=<YOUR_PROJECT_ID>-tf-state"

terraform {
  required_version = ">= 1.6.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}
