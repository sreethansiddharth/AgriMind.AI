"""Email and SMS provider adapters."""
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import DevOutbox

log = logging.getLogger("agrimind.messaging")


def send_email(db, to: str, subject: str, body: str) -> None:
    s = get_settings()
    if s.email_provider == "dev_outbox":
        if not s.is_dev:
            raise RuntimeError("dev_outbox email provider must not be used in production")
        db.add(DevOutbox(channel="email", recipient=to, subject=subject, body=body))
        return
    if s.email_provider == "smtp":
        msg = EmailMessage()
        msg["From"] = s.smtp_from
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as smtp:
                smtp.starttls()
                if s.smtp_user:
                    smtp.login(s.smtp_user, s.smtp_password or "")
                smtp.send_message(msg)
        except (OSError, smtplib.SMTPException):
            log.exception("Email delivery failed")  # body intentionally not logged (may contain codes)
        return
    raise RuntimeError(f"Unknown email provider {s.email_provider}")


def sms_enabled() -> bool:
    return get_settings().sms_provider != "disabled"


def send_sms(db, to: str, body: str) -> None:
    s = get_settings()
    if s.sms_provider == "disabled":
        raise AppError(503, "sms_unavailable", "SMS is not available right now. Please use email.")
    if s.sms_provider == "dev_outbox":
        if not s.is_dev:
            raise RuntimeError("dev_outbox SMS provider must not be used in production")
        db.add(DevOutbox(channel="sms", recipient=to, subject="SMS", body=body))
        return
    # Add an approved DLT-registered SMS gateway adapter here.
    raise RuntimeError(f"Unknown SMS provider {s.sms_provider}")
