"""Application settings, read from the environment and ``.env``."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- API keys -----------------------------------------------------------
    anthropic_api_key: str = ""  # not used in Part-01
    openai_api_key: str = ""

    # --- Postgres -----------------------------------------------------------
    postgres_user: str = "substack_brain"
    postgres_password: str = "substack_brain_pw"
    postgres_db: str = "substack_brain"
    postgres_host: str = "localhost"
    postgres_port: int = 5433

    # --- Inngest ------------------------------------------------------------
    inngest_app_id: str = "substack-brain"
    inngest_dev: bool = True
    # Where the app talks to the Inngest dev server (events + REST API).
    inngest_base_url: str = "http://localhost:8288"
    # Where *you* open the Inngest UI in a browser (used for trace links).
    inngest_ui_url: str = "http://localhost:8288"

    # --- Ingestion ----------------------------------------------------------
    articles_per_publication: int = 5
    chunk_size: int = 1000
    chunk_overlap: int = 150
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    # USD per 1M input tokens for the embedding model, used for the costs table.
    embedding_usd_per_mtok: float = 0.02
    http_timeout_seconds: float = 20.0
    user_agent: str = "substack-brain/0.1 (+https://github.com/)"
    # Extra hosts articles may be fetched from, comma-separated, on top of the
    # hosts of publications you have added.
    extra_allowed_hosts: str = ""
    # Kill/resume demo only: sleep this long inside `embed` before calling
    # OpenAI, so there is time to hit Ctrl+C mid-step. Keep 0 normally.
    demo_embed_delay_seconds: float = 0.0

    @property
    def database_url(self) -> str:
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def extra_hosts(self) -> set[str]:
        return {h.strip().lower() for h in self.extra_allowed_hosts.split(",") if h.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()
