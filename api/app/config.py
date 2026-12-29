from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # The app connects as a role WITHOUT superuser/BYPASSRLS, so RLS always applies to it.
    # Left empty: same server as the migrations, but logged in as krudesk_app.
    database_url: str = ""
    # Migrations run as the table owner.
    migration_database_url: str = "postgresql+psycopg://krudesk:krudesk@localhost:5432/krudesk"
    app_db_password: str = "krudesk_app"

    cookie_secure: bool = False
    session_days: int = 14
    # Render sets RENDER_EXTERNAL_URL itself; PUBLIC_URL wins when both are set.
    public_url: str = Field(
        "http://localhost:5173",
        validation_alias=AliasChoices("PUBLIC_URL", "RENDER_EXTERNAL_URL"),
    )
    # Set in production to serve the built frontend from the API (single deployable).
    static_dir: str = ""

    @model_validator(mode="after")
    def complete_database_urls(self):
        # Hosts hand out postgresql:// (or postgres://) URLs; SQLAlchemy needs the driver named.
        owner = make_url(self.migration_database_url).set(drivername="postgresql+psycopg")
        if self.database_url:
            app = make_url(self.database_url).set(drivername="postgresql+psycopg")
        else:
            app = owner.set(username="krudesk_app", password=self.app_db_password)
        self.migration_database_url = owner.render_as_string(hide_password=False)
        self.database_url = app.render_as_string(hide_password=False)
        return self


settings = Settings()
