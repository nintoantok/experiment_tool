from pydantic_settings import BaseSettings
from pydantic import Field
from functools import lru_cache

# Allowed frontend origins (for both CORS and JWT azp validation)
ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:3001",
    "https://dev.devlift.ai",
    "https://devlift.ai",
    "https://devlift-regobs-dev.vercel.app",
    "https://devlift-regobs.vercel.app",
    "https://*.devlift.ai", 
    "https://vance-devlift.vercel.app", 
    "https://vance.devlift.ai",
    "https://aspora.devlift.ai",
]


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Database settings
    db_user: str = Field(alias="DB_USER")
    db_password: str = Field(alias="DB_PASSWORD")
    db_host: str = Field(default="localhost", alias="DB_HOST")
    db_port: int = Field(default=5432, alias="DB_PORT")
    db_name: str = Field(alias="DB_NAME")

    # Datadog settings
    datadog_api_key: str = Field(alias="DATADOG_API_KEY")
    datadog_app_key: str = Field(alias="DATADOG_APP_KEY")
    datadog_base_url: str = Field(alias="DATADOG_BASE_URL")

    # Clerk settings
    clerk_signing_secret: str = Field(alias="SIGNING_SECRET")
    clerk_secret_key: str = Field(alias="CLERK_SECRET_KEY")
    clerk_issuer: str = Field(alias="CLERK_ISSUER")
    clerk_jwks_url: str = Field(alias="CLERK_JWKS_URL")

    # GitHub settings
    github_token: str = Field(default="", alias="GITHUB_TOKEN")
    github_base_url: str = Field(default="https://api.github.com", alias="GITHUB_BASE_URL")

    # OpenAI settings
    openai_api_key: str = Field(alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4o", alias="OPENAI_MODEL")
    openai_temperature: float = Field(default=0.7, alias="OPENAI_TEMPERATURE")
    chat_message_threshold: int = Field(default=10, alias="CHAT_MESSAGE_THRESHOLD")

    # LangFuse settings
    langfuse_secret_key: str = Field(default="", alias="LANGFUSE_SECRET_KEY")
    langfuse_public_key: str = Field(default="", alias="LANGFUSE_PUBLIC_KEY")
    langfuse_host: str = Field(default="https://cloud.langfuse.com", alias="LANGFUSE_HOST")

    # Infrastructure settings - Git folder structure
    infra_version_index: str = Field(default="01", alias="INFRA_VERSION_INDEX")
    infra_region_dev: str = Field(default="ap-south-1", alias="INFRA_REGION_DEV")
    infra_region_staging: str = Field(default="ap-south-1", alias="INFRA_REGION_STAGING")
    infra_region_prod: str = Field(default="us-west-2", alias="INFRA_REGION_PROD")
    infra_resource_type: str = Field(default="s3-bucket", alias="INFRA_RESOURCE_TYPE")

    # Datadog Terraform settings
    datadog_terraform_repo: str = Field(default="", alias="DATADOG_TERRAFORM_REPO")  # Format: "owner/repo"
    datadog_terraform_branch: str = Field(default="main", alias="DATADOG_TERRAFORM_BRANCH")  # Used for direct commit workflow
    datadog_use_terragrunt: bool = Field(default=False, alias="DATADOG_USE_TERRAGRUNT")  # Feature flag to enable Terragrunt mode
    datadog_use_pr_workflow: bool = Field(default=False, alias="DATADOG_USE_PR_WORKFLOW")  # Use PR workflow (GitOps) instead of direct commit

    # Application branding
    app_name: str = Field(default="DevLift", alias="APP_NAME")  # Application name used in PR descriptions and messages

    # Kong Gateway route validation settings
    kong_enable_duplicate_check: bool = Field(
        default=True,
        alias="KONG_ENABLE_DUPLICATE_CHECK",
        description="Enable duplicate route validation (default: True). Set to False to allow duplicate routes (not recommended for production)."
    )
    kong_enable_enhanced_error_messages: bool = Field(
        default=True,
        alias="KONG_ENABLE_ENHANCED_ERROR_MESSAGES",
        description="Enable enhanced error messages with PR context for duplicate routes (default: True)."
    )

    @property
    def sync_database_url(self) -> str:
        """Construct the synchronous database URL (for Alembic)."""
        return f"postgresql://{self.db_user}:{self.db_password}@{self.db_host}:{self.db_port}/{self.db_name}"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


# Convenience instance for importing
settings = get_settings()
