from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://marches:marches@localhost:5432/marches"
    redis_url: str | None = "redis://localhost:6379/0"
    secret_key: str = "dev-insecure-secret-change-me"
    public_url: str = "http://localhost:5173"
    storage_path: str = "./storage"
    max_upload_mb: int = 25
    # Total uploads per campaign, and uploads per person per hour.
    campaign_storage_mb: int = 2000
    uploads_per_hour: int = 30
    # Serve the interactive API docs at /api/docs (always on with DEV_LOGIN).
    api_docs: bool = False

    discord_client_id: str = ""
    discord_client_secret: str = ""
    # Shared secret the Discord bot sends as "Authorization: Bot <token>". At least 32 characters;
    # leave empty to turn the bot API off. Generate with: openssl rand -hex 32
    bot_api_token: str = ""

    # D&D Beyond import. The link route reads a public sheet from D&D Beyond's undocumented character
    # service; switch it off here if D&D Beyond blocks the server (pasting the JSON still works), or
    # point it at a new address if the endpoint moves.
    ddb_import_enabled: bool = True
    ddb_character_api: str = "https://character-service.dndbeyond.com/character/v5/character"
    # Sheet imports per person per hour, and link fetches per server per day.
    sheet_imports_per_hour: int = 20
    ddb_fetches_per_day: int = 300

    # Lets you sign in by typing a name, without Discord. Never enable in production.
    dev_login: bool = False

    session_max_age_days: int = 30

    # "text" for people, "json" for log shippers (one object per line, with request_id).
    log_format: str = "text"
    log_level: str = "INFO"
    # Database connections per process (pool + overflow); keep the total across processes under
    # Postgres max_connections. Requests beyond this wait up to db_pool_timeout seconds, then get a 503.
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_timeout: int = 10

    @property
    def secure_cookies(self) -> bool:
        return self.public_url.startswith("https://")

    @property
    def discord_redirect_uri(self) -> str:
        return f"{self.public_url.rstrip('/')}/api/auth/discord/callback"


@lru_cache
def get_settings() -> Settings:
    return Settings()
