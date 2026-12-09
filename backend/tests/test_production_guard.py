import pytest

from app.core.config import Settings

DEFAULT_SECRET = "dev-insecure-secret-change-me-0123456789abcdef"
DEFAULT_ADMIN_PASSWORD = "ChangeMe!Admin2026"
DEFAULT_WEBHOOK = "dev-webhook-secret"

GOOD_SECRET = "k" * 48
GOOD_ADMIN_PASSWORD = "Str0ng-Admin-Passw0rd-xyz"
GOOD_WEBHOOK = "whsec-unit-test-value-123"


def prod(**overrides) -> Settings:
    values = dict(
        env="production",
        secret_key=GOOD_SECRET,
        bootstrap_admin_password=GOOD_ADMIN_PASSWORD,
        cookie_secure=True,
        payment_webhook_secret=GOOD_WEBHOOK,
        email_provider="smtp",
    )
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_default_secret_key_refused_in_production():
    with pytest.raises(ValueError, match="secret_key"):
        prod(secret_key=DEFAULT_SECRET)


def test_short_secret_key_refused():
    with pytest.raises(ValueError, match="secret_key"):
        prod(secret_key="short-key")


def test_default_admin_password_refused():
    with pytest.raises(ValueError, match="bootstrap_admin_password"):
        prod(bootstrap_admin_password=DEFAULT_ADMIN_PASSWORD)


def test_insecure_cookies_refused():
    with pytest.raises(ValueError, match="cookie_secure"):
        prod(cookie_secure=False)


def test_default_webhook_secret_refused():
    with pytest.raises(ValueError, match="payment_webhook_secret"):
        prod(payment_webhook_secret=DEFAULT_WEBHOOK)


def test_dev_mailbox_refused():
    with pytest.raises(ValueError, match="email_provider"):
        prod(email_provider="dev_outbox")


def test_all_problems_listed_together():
    with pytest.raises(ValueError) as exc:
        prod(
            secret_key=DEFAULT_SECRET,
            bootstrap_admin_password=DEFAULT_ADMIN_PASSWORD,
            cookie_secure=False,
            payment_webhook_secret=DEFAULT_WEBHOOK,
            email_provider="dev_outbox",
        )
    message = str(exc.value)
    for name in ("secret_key", "bootstrap_admin_password", "cookie_secure",
                 "payment_webhook_secret", "email_provider"):
        assert name in message
    for value in (DEFAULT_SECRET, DEFAULT_ADMIN_PASSWORD, DEFAULT_WEBHOOK):
        assert value not in message


def test_safe_production_settings_accepted():
    s = prod()
    assert s.env == "production"


def test_development_defaults_still_accepted():
    s = Settings(_env_file=None, env="development", secret_key=DEFAULT_SECRET,
                 bootstrap_admin_password=DEFAULT_ADMIN_PASSWORD, cookie_secure=False,
                 payment_webhook_secret=DEFAULT_WEBHOOK, email_provider="dev_outbox")
    assert s.is_dev


def test_docs_off_in_production_on_in_development():
    from app.main import docs_urls

    assert docs_urls(prod()) == (None, None)
    dev = Settings(_env_file=None, env="development")
    assert docs_urls(dev) == (f"{dev.api_prefix}/docs", f"{dev.api_prefix}/openapi.json")


def test_error_text_never_contains_setting_values():
    # pydantic appends input_value={...} to validator errors unless hidden; no raw value may reach the message.
    secret = "SHORT-LEAKMARK-001"  # 18 chars: short and not the default
    admin = "Leak-Admin-Marker-Pw-7"
    webhook = "leak-webhook-marker-9"
    with pytest.raises(ValueError) as exc:
        Settings(_env_file=None, env="production", secret_key=secret, bootstrap_admin_password=admin, cookie_secure=False, payment_webhook_secret=webhook, email_provider="dev_outbox")
    message = str(exc.value) + repr(exc.value)
    for value in (secret, admin, webhook, "LEAKMARK", "Marker"):
        assert value not in message
    assert "input_value" not in message


def test_misspelled_environment_name_is_refused():
    with pytest.raises(ValueError):
        Settings(_env_file=None, env="prod")
