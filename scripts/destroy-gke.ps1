<#
.SYNOPSIS
  Destroys GKE Dev infrastructure cleanly to protect your GCP trial balance.
#>
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$TfDir = Join-Path $RepoRoot "infrastructure\terraform\environments\dev"

Push-Location $TfDir
try {
    & C:\Terraform\terraform.exe destroy -auto-approve
} finally {
    Pop-Location
}
