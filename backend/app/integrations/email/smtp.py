"""Outbound mail. Plain text only."""

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from app.core.config import Settings


@dataclass(frozen=True, slots=True)
class OutgoingEmail:
    to_addr: str
    subject: str
    body: str
    in_reply_to: str | None = None
    references: tuple[str, ...] = ()


def send(settings: Settings, sender_name: str, email: OutgoingEmail) -> str:
    """Send one message and return its Message-ID. Blocking: call through asyncio.to_thread."""
    message = EmailMessage()
    message_id = make_msgid(domain=settings.org_email.partition("@")[2] or None)
    message["Message-ID"] = message_id
    message["From"] = formataddr((sender_name, settings.org_email))
    message["To"] = email.to_addr
    message["Subject"] = email.subject
    # RFC 3834: tells other auto-responders this is machine-sent, so they do not answer it.
    message["Auto-Submitted"] = "auto-generated"
    if email.in_reply_to:
        message["In-Reply-To"] = email.in_reply_to
    if email.references:
        message["References"] = " ".join(email.references)
    message.set_content(email.body)

    password = settings.smtp_password.get_secret_value()
    if settings.smtp_port == 465:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=30) as server:
            server.login(settings.smtp_user, password)
            server.send_message(message)
    else:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as server:
            server.starttls()
            server.login(settings.smtp_user, password)
            server.send_message(message)
    return message_id
