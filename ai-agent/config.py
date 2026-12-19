import os
from dataclasses import dataclass, field
from typing import Set


@dataclass(frozen=True)
class AgentSettings:
    gcp_project_id: str = os.getenv("GCP_PROJECT_ID", "")
    gcp_region: str = os.getenv("GCP_REGION", "asia-south2")
    vertex_ai_location: str = os.getenv("VERTEX_AI_LOCATION", "asia-south1")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    gemini_max_output_tokens: int = int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "1024"))

    prometheus_url: str = os.getenv("PROMETHEUS_URL", "http://prometheus:9090")
    github_token: str = os.getenv("GITHUB_TOKEN", "")
    github_repo: str = os.getenv("GITHUB_REPO", "your-org/kubesentinel-ai")

    require_human_approval: bool = os.getenv("REMEDIATION_REQUIRE_APPROVAL", "true").lower() == "true"
    max_replicas_limit: int = int(os.getenv("MAX_REPLICAS_LIMIT", "10"))
    allowed_namespaces: Set[str] = field(
        default_factory=lambda: set(
            ns.strip() for ns in os.getenv("ALLOWED_NAMESPACES", "dev,prod,default").split(",") if ns.strip()
        )
    )

    inventory_url: str = os.getenv("INVENTORY_SERVICE_URL", "http://inventory-service:8001")
    order_url: str = os.getenv("ORDER_SERVICE_URL", "http://order-service:3002")
    user_url: str = os.getenv("USER_SERVICE_URL", "http://user-service:3001")
    frontend_url: str = os.getenv("FRONTEND_URL", "http://frontend:3000")


settings = AgentSettings()
