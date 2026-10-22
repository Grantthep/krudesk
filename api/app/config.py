from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # The app connects as a role WITHOUT superuser/BYPASSRLS, so RLS always applies to it.
    database_url: str = "postgresql+psycopg://krudesk_app:krudesk_app@localhost:5432/krudesk"
    # Migrations run as the table owner.
    migration_database_url: str = "postgresql+psycopg://krudesk:krudesk@localhost:5432/krudesk"
    app_db_password: str = "krudesk_app"

    cookie_secure: bool = False
    session_days: int = 14
    upload_dir: str = "uploads"
    public_url: str = "http://localhost:5173"
    # Set in production to serve the built frontend from the API (single deployable).
    static_dir: str = ""


settings = Settings()
