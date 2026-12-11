"""Application settings, loaded from environment variables (prefix AGRIMIND_) or a .env file."""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The backend folder. Relative paths (.env, the SQLite file, storage) are resolved against it, so the server behaves
# the same whichever folder it is started from.
BACKEND_DIR = Path(__file__).resolve().parents[2]


_DEFAULT_SECRET_KEY = "dev-insecure-secret-change-me-0123456789abcdef"
_DEFAULT_ADMIN_PASSWORD = "ChangeMe!Admin2026"
_DEFAULT_WEBHOOK_SECRET = "dev-webhook-secret"
_DEFAULT_VAPID_SUBJECT = "mailto:admin@agrimind.local"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGRIMIND_", env_file=BACKEND_DIR / ".env", extra="ignore",
        hide_input_in_errors=True,  # validator errors must never echo setting values (secrets)
    )

    env: Literal["development", "test", "production"] = "development"  # a typo such as "prod" fails at start-up
    app_name: str = "AgriMind AI"
    api_prefix: str = "/api/v1"

    database_url: str = "sqlite:///./agrimind.db"

    # Secrets: in production these must come from a managed secret store.
    secret_key: str = "dev-insecure-secret-change-me-0123456789abcdef"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30
    session_idle_days: int = 30
    cookie_secure: bool = False
    cookie_domain: str | None = None
    frontend_origin: str = "http://localhost:5173"

    # Verification / reset token lifetimes
    email_verification_ttl_hours: int = 24
    password_reset_ttl_minutes: int = 30
    otp_ttl_minutes: int = 10
    otp_max_attempts: int = 5
    resend_cooldown_seconds: int = 60

    # Login throttling
    max_failed_logins: int = 8
    lockout_minutes: int = 15

    # Uploads / object storage
    storage_dir: str = "./storage"
    max_upload_mb: int = 10
    max_image_pixels: int = 40_000_000
    stored_image_max_side: int = 2048

    # Providers (adapters can be swapped without touching business logic)
    email_provider: str = "dev_outbox"  # dev_outbox | smtp
    # Web Push (phone/desktop notifications). Generate keys with: python -m app.providers.push
    vapid_public_key: str | None = None
    vapid_private_key: str | None = None
    vapid_subject: str = "mailto:admin@agrimind.local"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "AgriMind AI <no-reply@agrimind.local>"

    sms_provider: str = "dev_outbox"  # disabled | dev_outbox

    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str = "http://localhost:8000/api/v1/auth/google/callback"

    weather_provider: str = "open_meteo"  # open_meteo | disabled
    # Optional Open-Meteo commercial key (AGRIMIND_WEATHER_API_KEY). Without one the free, non-commercial API is used (no key needed).
    weather_api_key: str = ""
    weather_cache_minutes: int = 15

    vision_provider: str = "auto"  # auto (Gemini/Claude when credentials exist, else colour analysis) | gemini | claude | symptom_features
    vision_model: str = "claude-opus-5-5"
    vision_effort: str = "medium"  # low | medium | high
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    crop_gemini_api_key: str | None = None
    plant_classifier_enabled: bool = True  # trained leaf-condition model (app/ai/models); skipped automatically if the files are missing

    payment_provider: str = "dev"  # dev | razorpay
    payment_webhook_secret: str = "dev-webhook-secret"
    razorpay_key_id: str | None = None
    razorpay_key_secret: str | None = None
    gst_rate: float = 0.18
    grace_period_days: int = 7

    # Mandi prices from data.gov.in. Register for a free key there (AGRIMIND_DATA_GOV_API_KEY); without it the limited sample key is used.
    data_gov_api_key: str | None = None
    market_auto_refresh: bool = True
    market_refresh_minutes: int = 360
    calendar_reminders: bool = True  # one morning message a day listing the farm jobs due

    jobs_eager: bool = False  # run background jobs inline (tests)
    # Groundwater agent: how often the background refresher looks for new CGWB well readings (WRIS telemetry arrives every few hours),
    # and how long a block's CGWB category is trusted before the agent searches again (the assessment is published once a year).
    groundwater_auto_refresh: bool = True
    groundwater_refresh_minutes: int = 180
    groundwater_category_days: int = 30
    groundwater_gemini_model: str | None = None  # defaults to the assistant's Gemini model

    # Farm assistant (Claude). The key may also come from ANTHROPIC_API_KEY or an `ant auth login` profile.
    assistant_enabled: bool = True
    assistant_model: str = "claude-opus-5-5"
    # Which AI answers the farm assistant: auto = Claude if its key is set, else Gemini if a Google AI Studio key is set,
    # else the rule-based basic mode | claude | gemini | basic
    assistant_provider: str = "auto"
    # The assistant reasons over numbers and tools, so it uses the full Flash model; the lite model stays as a fallback.
    assistant_gemini_model: str | None = "gemini-3.5-flash"
    anthropic_api_key: str | None = None

    bootstrap_admin_email: str | None = "admin@agrimind.local"
    bootstrap_admin_password: str | None = "ChangeMe!Admin2026"

    @model_validator(mode="after")
    def _anchor_relative_paths(self):
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix) and not self.database_url.startswith(prefix + "/"):
            rel = self.database_url[len(prefix):]
            if rel and rel != ":memory:" and not Path(rel).is_absolute():
                self.database_url = prefix + (BACKEND_DIR / rel).resolve().as_posix()
        if not Path(self.storage_dir).is_absolute():
            self.storage_dir = str((BACKEND_DIR / self.storage_dir).resolve())
        return self

    @model_validator(mode="after")
    def _refuse_unsafe_production(self):
        # Production safety check from the 2026-12 security audit: names the failing settings, never their values.
        if self.env != "production":
            return self
        problems = []
        if self.secret_key == _DEFAULT_SECRET_KEY or len(self.secret_key) < 32:
            problems.append("secret_key (must be a unique value of at least 32 characters)")
        if self.bootstrap_admin_password == _DEFAULT_ADMIN_PASSWORD:
            problems.append("bootstrap_admin_password (must not be the built-in default)")
        if not self.cookie_secure:
            problems.append("cookie_secure (must be true)")
        if self.payment_webhook_secret == _DEFAULT_WEBHOOK_SECRET:
            problems.append("payment_webhook_secret (must not be the built-in default)")
        if self.email_provider == "dev_outbox":
            problems.append("email_provider (must not be dev_outbox)")
        if self.vapid_public_key and self.vapid_private_key and self.vapid_subject == _DEFAULT_VAPID_SUBJECT:
            problems.append("vapid_subject (must be a real contact when push is on, not the built-in placeholder)")
        if problems:
            raise ValueError("Unsafe production settings: " + "; ".join(problems))
        return self

    @property
    def is_dev(self) -> bool:
        return self.env in ("development", "test")


@lru_cache
def get_settings() -> Settings:
    return Settings()
