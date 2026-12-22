<#
.SYNOPSIS
  One-shot GKE Dev Deployment script for KubeSentinel AI.
  Uses gcloud.cmd (bypasses unsigned gcloud.ps1 ExecutionPolicy restrictions) and Terraform.
#>
$ErrorActionPreference = "Stop"

$ProjectId = "gen-lang-client-0162269536"
$Region = "asia-south2"
$Zone = "asia-south2-a"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$TfDir = Join-Path $RepoRoot "infrastructure\terraform\environments\dev"

Write-Host "=== [1/6] Configuring gcloud project & checking auth ===" -ForegroundColor Cyan
& gcloud.cmd config set project $ProjectId
$activeAcct = & gcloud.cmd auth list --filter="status:ACTIVE" --format="value(account)"
if (-not $activeAcct) {
    Write-Host "No active gcloud account found. Opening browser login..." -ForegroundColor Yellow
    & gcloud.cmd auth login
    & gcloud.cmd auth application-default login
}

Write-Host "=== [2/6] Ensuring kubectl & gke-gcloud-auth-plugin are installed ===" -ForegroundColor Cyan
& gcloud.cmd components install kubectl gke-gcloud-auth-plugin --quiet

Write-Host "=== [3/6] Provisioning GKE Dev Infrastructure via Terraform ===" -ForegroundColor Cyan
Push-Location $TfDir
try {
    & C:\Terraform\terraform.exe init
    & C:\Terraform\terraform.exe plan -out=dev.tfplan
    & C:\Terraform\terraform.exe apply -auto-approve dev.tfplan
} finally {
    Pop-Location
}

Write-Host "=== [4/6] Building & Pushing 5 Container Images via Cloud Build ===" -ForegroundColor Cyan
Push-Location $RepoRoot
try {
    & gcloud.cmd builds submit --config cloudbuild.yaml --project $ProjectId .
} finally {
    Pop-Location
}

Write-Host "=== [5/6] Connecting kubectl & Deploying KubeSentinel AI (dev) ===" -ForegroundColor Cyan
& gcloud.cmd container clusters get-credentials kubesentinel-dev-gke --zone $Zone --project $ProjectId
& kubectl.exe create namespace dev --dry-run=client -o yaml | & kubectl.exe apply -f -
& kubectl.exe apply -k (Join-Path $RepoRoot "kubernetes\overlays\dev")
& kubectl.exe rollout restart deployment/frontend deployment/user-service deployment/order-service deployment/inventory-service deployment/ai-agent deployment/prometheus deployment/grafana -n dev

Write-Host "=== [6/6] Waiting for rollouts and fetching LoadBalancer IPs ===" -ForegroundColor Cyan
& kubectl.exe rollout status deployment/frontend -n dev --timeout=300s
& kubectl.exe rollout status deployment/ai-agent -n dev --timeout=300s
& kubectl.exe rollout status deployment/grafana -n dev --timeout=300s
& kubectl.exe get pods,svc -n dev
