import json
from types import SimpleNamespace

import pytest
import pywebpush
from pywebpush import WebPushException
from py_vapid import Vapid

from app.core.config import Settings
from app.models import PushSubscription
from app.providers import push

FAKE_ENDPOINT = "https://push.example.com/send/fake-endpoint-token"


def make_sub() -> PushSubscription:
    return PushSubscription(endpoint=FAKE_ENDPOINT, p256dh="fake-p256dh", auth="fake-auth", device="Test phone")


def configure(monkeypatch, public="pub", private="priv", subject="mailto:owner@example.com"):
    monkeypatch.setattr(push, "get_settings", lambda: SimpleNamespace(
        vapid_public_key=public, vapid_private_key=private, vapid_subject=subject))


def test_send_success(monkeypatch):
    configure(monkeypatch)
    calls = {}

    def fake(**kwargs):
        calls.update(kwargs)
        return SimpleNamespace(status_code=201)

    monkeypatch.setattr(pywebpush, "webpush", fake)
    result = push.send(make_sub(), {"title": "Hi", "body": "There"})
    assert result == push.PushResult(ok=True, status=201, gone=False, error=None)
    assert calls["ttl"] == 3600 and calls["timeout"] == 10
    assert json.loads(calls["data"]) == {"title": "Hi", "body": "There"}
    assert calls["subscription_info"] == {"endpoint": FAKE_ENDPOINT, "keys": {"p256dh": "fake-p256dh", "auth": "fake-auth"}}
    assert calls["vapid_claims"] == {"sub": "mailto:owner@example.com"}


@pytest.mark.parametrize("status", [404, 410])
def test_send_gone_on_404_and_410(monkeypatch, status):
    configure(monkeypatch)

    def fake(**kwargs):
        raise WebPushException("gone " + FAKE_ENDPOINT, response=SimpleNamespace(status_code=status))

    monkeypatch.setattr(pywebpush, "webpush", fake)
    result = push.send(make_sub(), {})
    assert result.ok is False and result.gone is True and result.status == status


def test_send_other_failure_hides_details(monkeypatch):
    configure(monkeypatch)

    def fake(**kwargs):
        raise WebPushException("failed for " + FAKE_ENDPOINT, response=SimpleNamespace(status_code=500))

    monkeypatch.setattr(pywebpush, "webpush", fake)
    result = push.send(make_sub(), {})
    assert result.ok is False and result.gone is False and result.status == 500
    assert result.error == "WebPushException"
    assert "example.com" not in result.error

    def boom(**kwargs):
        raise RuntimeError(FAKE_ENDPOINT)

    monkeypatch.setattr(pywebpush, "webpush", boom)
    result = push.send(make_sub(), {})
    assert result.ok is False and result.status is None and result.error == "RuntimeError"


def test_not_configured_without_keys(monkeypatch):
    configure(monkeypatch, public=None, private=None)
    assert push.configured() is False
    configure(monkeypatch, public="pub", private=None)
    assert push.configured() is False
    configure(monkeypatch)
    assert push.configured() is True


def test_generated_keys_round_trip(monkeypatch):
    public, private = push.generate_keys()
    configure(monkeypatch, public=public, private=private)
    seen = {}

    def fake(**kwargs):
        seen.update(kwargs)
        return SimpleNamespace(status_code=201)

    monkeypatch.setattr(pywebpush, "webpush", fake)
    assert push.send(make_sub(), {"a": 1}).ok is True
    vapid = Vapid.from_string(seen["vapid_private_key"])
    assert seen["vapid_private_key"] == private
    assert "=" not in public and "=" not in private
    from py_vapid.utils import b64urlencode
    from cryptography.hazmat.primitives import serialization
    raw_public = vapid.public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    assert b64urlencode(raw_public) == public and len(raw_public) == 65


def test_production_guard_rejects_placeholder_subject_when_push_on():
    base = dict(env="production", secret_key="k" * 48, bootstrap_admin_password="Str0ng-Admin-Passw0rd-xyz",
                cookie_secure=True, payment_webhook_secret="whsec-unit-test-value-123", email_provider="smtp")
    with pytest.raises(ValueError, match="vapid_subject"):
        Settings(_env_file=None, vapid_public_key="fakepub", vapid_private_key="fakepriv", **base)
    Settings(_env_file=None, **base)
    Settings(_env_file=None, vapid_public_key="fakepub", vapid_private_key="fakepriv",
             vapid_subject="mailto:owner@example.com", **base)
