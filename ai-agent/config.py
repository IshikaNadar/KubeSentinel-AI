import os
from dataclasses import dataclass, field
from typing import Set


@dataclass(frozen=True)
class AgentSettings:
    gcp_project_id: str = os.getenv("GCP_PROJECT_ID", "")
    gcp_region: str = os.getenv("GCP_REGION", "asia-south2")
    vertex_ai_location: str = os.getenv("VERTEX_AI_LOCATION", "us-central1")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    gemini_max_output_tokens: int = int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "1024"))

    default_namespace: str = os.getenv("DEFAULT_NAMESPACE", "dev")
    prometheus_url: str = os.getenv("PROMETHEUS_URL", "http://prometheus:9090")
    github_token: str = os.getenv("GITHUB_TOKEN", "")
    github_repo: str = os.getenv("GITHUB_REPO", "IshikaNadar/KubeSentinel-AI")
    terraform_drift_report_path: str = os.getenv("TERRAFORM_DRIFT_REPORT_PATH", "")

    require_human_approval: bool = os.getenv("REMEDIATION_REQUIRE_APPROVAL", "true").lower() == "true"
    max_replicas_limit: int = int(os.getenv("MAX_REPLICAS_LIMIT", "6"))
    allowed_namespaces: Set[str] = field(
        default_factory=lambda: set(
            ns.strip() for ns in os.getenv("ALLOWED_NAMESPACES", "dev").split(",") if ns.strip()
        )
    )
    allowed_actions: Set[str] = field(
        default_factory=lambda: {"restart_deployment", "scale_deployment", "rollback_deployment"}
    )
    latency_sla_seconds: float = float(os.getenv("LATENCY_SLA_SECONDS", "1.0"))
    rollout_timeout_seconds: int = int(os.getenv("ROLLOUT_TIMEOUT_SECONDS", "90"))

    postgres_host: str = os.getenv("POSTGRES_HOST", "postgres")
    postgres_port: int = int(os.getenv("POSTGRES_PORT", "5432"))
    postgres_db: str = os.getenv("POSTGRES_DB", "kubesentinel")
    postgres_user: str = os.getenv("POSTGRES_USER", "kubesentinel")
    postgres_password: str = os.getenv("POSTGRES_PASSWORD", "")

    inventory_url: str = os.getenv("INVENTORY_SERVICE_URL", "http://inventory-service:8001")
    order_url: str = os.getenv("ORDER_SERVICE_URL", "http://order-service:3002")
    user_url: str = os.getenv("USER_SERVICE_URL", "http://user-service:3001")
    frontend_url: str = os.getenv("FRONTEND_URL", "http://frontend:3000")


settings = AgentSettings()
