"""Inbound mail by IMAP UID. Messages are never marked as read."""

from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parseaddr

from imap_tools import AND, MailBox, MailMessage

from app.core.config import Settings

MAX_BODY_CHARS = 20_000
INBOX = "INBOX"
JUNK = "\\Junk"  # the special-use flag; the folder's name varies by provider and language


@dataclass(frozen=True, slots=True)
class IncomingEmail:
    uid: int
    message_id: str
    in_reply_to: str | None
    references: tuple[str, ...]
    from_addr: str
    to_addr: str
    subject: str
    body_text: str
    content_type: str
    headers: dict[str, str]
    received_at: datetime


@dataclass(frozen=True, slots=True)
class FetchResult:
    uidvalidity: int
    last_uid: int
    emails: tuple[IncomingEmail, ...]


def _headers(message: MailMessage) -> dict[str, tuple[str, ...]]:
    return dict(message.headers)  # a lazy mapping in imap-tools; lower-cased names


def _header(message: MailMessage, name: str) -> str:
    values = _headers(message).get(name.lower(), ())
    return " ".join(values[0].split()) if values else ""  # no CR/LF survives into a header


def _to_incoming(message: MailMessage) -> IncomingEmail:
    # Only the plain-text part is kept; raw HTML is never stored or rendered.
    # shortcut: HTML-only mail arrives with an empty body, convert it to text if that turns up.
    body = message.text or ""
    received = message.date if message.date.tzinfo else message.date.replace(tzinfo=UTC)
    return IncomingEmail(
        uid=int(message.uid or 0),
        message_id=_header(message, "message-id") or f"<no-id-{message.uid}@local>",
        in_reply_to=_header(message, "in-reply-to") or None,
        references=tuple(_header(message, "references").split()),
        from_addr=parseaddr(message.from_)[1].lower(),
        to_addr=parseaddr(message.to[0])[1].lower() if message.to else "",
        subject=" ".join(message.subject.split())[:500],
        body_text=body[:MAX_BODY_CHARS],
        content_type=_header(message, "content-type"),
        headers={name: values[0] for name, values in _headers(message).items() if values},
        received_at=received.astimezone(UTC),
    )


def fetch_new(
    settings: Settings, folder: str, uidvalidity: int | None, last_uid: int | None
) -> FetchResult:
    """Messages in `folder` (INBOX or JUNK) with a UID above last_uid.

    Blocking: call through asyncio.to_thread. With no saved position, or after the server
    renumbered the mailbox (UIDVALIDITY changed), nothing is returned and the position jumps to
    the newest message: old mail is never processed.
    """
    with MailBox(settings.imap_host, settings.imap_port).login(
        settings.imap_user, settings.imap_password.get_secret_value(), INBOX
    ) as mailbox:
        if folder == JUNK:
            junk = next((f.name for f in mailbox.folder.list() if JUNK in f.flags), None)
            if junk is None:  # this server has no spam folder
                return FetchResult(uidvalidity or 0, last_uid or 0, ())
            folder = junk
            mailbox.folder.set(folder)
        status = mailbox.folder.status(folder, ["UIDVALIDITY", "UIDNEXT"])
        current_validity = int(status["UIDVALIDITY"])
        newest_uid = int(status["UIDNEXT"]) - 1
        if last_uid is None or uidvalidity != current_validity:
            return FetchResult(current_validity, newest_uid, ())
        if newest_uid <= last_uid:
            return FetchResult(current_validity, last_uid, ())
        messages = mailbox.fetch(AND(uid=f"{last_uid + 1}:*"), mark_seen=False, bulk=True, limit=50)
        emails = tuple(sorted((_to_incoming(m) for m in messages), key=lambda e: e.uid))
        # "n:*" always returns the newest message even when its UID is below n.
        emails = tuple(e for e in emails if e.uid > last_uid)
        return FetchResult(current_validity, max((e.uid for e in emails), default=last_uid), emails)
