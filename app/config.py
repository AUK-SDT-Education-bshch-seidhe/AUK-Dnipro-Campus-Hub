from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent

# shown in the README, so app.seed refuses it for a database that isn't local
DEFAULT_SEED_PASSWORD = "campus123"


class Settings(BaseSettings):
    database_url: str
    jwt_secret: str
    # a login lasts session_days without activity; while the user is active the token is renewed
    # once every session_refresh_hours, but never past session_max_days from the login
    session_days: int = 7
    session_refresh_hours: int = 24
    session_max_days: int = 30
    allowed_email_domain: str
    campus_timezone: str = "Europe/Kyiv"

    # emails go through Brevo's API if BREVO_API_KEY is set, else SMTP if SMTP_HOST is set,
    # else they are written to the server log
    app_url: str = "http://127.0.0.1:8000"
    reset_token_minutes: int = 10
    verify_email_hours: int = 24
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = "Dnipro Campus Hub <no-reply@auk.edu.ua>"
    brevo_api_key: str = ""

    # demo accounts from app.seed
    seed_password: str = DEFAULT_SEED_PASSWORD

    # production: link one css/bundle.css built by `python -m app.build_css` instead of every module
    css_bundle: bool = False

    # "production" turns on the secure cookie and HSTS and hides /docs; anything else is local development
    environment: str = "development"

    # error reports go to Sentry only when this is set (see app/monitoring.py)
    sentry_dsn: str = ""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        extra="ignore",
    )

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


settings = Settings()
