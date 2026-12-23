import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


def _load_dotenv_into_environ() -> None:
    """Loads key=value pairs from backend/.env into os.environ (without overwriting real OS env vars)."""
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


_load_dotenv_into_environ()


class Settings(BaseSettings):
    app_name: str = "LakeModel AI"
    app_env: str = "local"
    database_url: str = "sqlite:///./lakemodel_ai.db"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,https://lakemodelai.kwwlabs.dev,https://lakemodelai.kwwlab.dev"
    public_mcp_base_url: str = ""
    fixtures_dir: str = str(Path(__file__).resolve().parents[2] / "fixtures")

    # Auth, SSO & Governance flags (fail-closed defaults; configured via backend/.env or environment variables)
    sso_trusted_mode: str = "off"  # off | cloudflare_access | databricks_obo | proxy_header
    allow_local_dev_auth: bool = False  # Only honored when APP_ENV=local; never in production
    demo_persona_switcher: bool = False  # Only honored when APP_ENV=local; never in production
    admin_emails: str = ""  # Optional comma-separated admin email allowlist (empty = all signed-in users are admins for public preview)
    lakemodel_disable_auth_gate: bool = False  # Deprecated; use APP_ENV=local + ALLOW_LOCAL_DEV_AUTH=true
    otp_allow_dev_preview: bool | None = None

    # Optional SMTP Email & SMS OTP settings
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_pass: str = ""
    smtp_from: str = ""
    smtp_use_tls: bool = True
    admin_notify_email: str = ""
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""
    sms_webhook_url: str = ""

    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parents[1] / ".env"),
        extra="ignore",
    )


settings = Settings()
