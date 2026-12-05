"""Configuração central (variáveis de ambiente). Nunca logar valores de segredos."""
from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="V4SI_", extra="ignore")

    env: str = "development"
    database_url: str = "postgresql+psycopg://postgres@localhost:5433/v4si"
    secret_key: SecretStr = SecretStr("dev-only-change-me")
    access_token_minutes: int = 60 * 12
    cors_origins: list[str] = ["http://localhost:3000"]
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: SecretStr | None = None

    # IA (somente provedores gratuitos autorizados)
    groq_api_key: SecretStr | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_models: list[str] = ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"]

    # Integrações opcionais
    pagespeed_api_key: SecretStr | None = None
    google_service_account_file: str | None = None
    cases_spreadsheet_id: str | None = None
    google_ads_config_file: str | None = None  # google-ads.yaml
    google_ads_customer_id: str | None = None

    # Crawling
    crawler_user_agent: str = "V4SalesIntelligenceBot/0.1 (+pesquisa comercial; respeita robots.txt)"
    crawler_max_pages: int = 8
    crawler_timeout_s: float = 15.0
    crawler_max_bytes: int = 2_000_000
    use_browser: bool = False

    # Worker
    worker_concurrency: int = 3
    task_lease_seconds: int = 300

    upload_dir: str = "./data/uploads"
    max_upload_mb: int = 20

    feature_flags: dict[str, bool] = Field(default_factory=dict)


@lru_cache
def get_settings() -> Settings:
    return Settings()
