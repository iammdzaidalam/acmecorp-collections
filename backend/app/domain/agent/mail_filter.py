"""Deterministic reading of inbound mail: bounce/auto-reply detection, quotes, extraction."""

import re
import secrets
from collections.abc import Mapping
from typing import Literal

MailKind = Literal["customer", "auto_reply", "bounce"]

_OOO_SUBJECT_RE = re.compile(
    r"^\s*(?:(?:re|fw|fwd):\s*)*(?:auto(?:matic)?[\s-]?(?:reply|response)|autoreply|auto:"
    r"|out of (?:the )?office|ooo\b|on (?:annual )?leave|away from (?:the )?office)",
    re.IGNORECASE,
)
_BULK_PRECEDENCE = {"bulk", "junk", "list", "auto_reply"}


def classify_mail(
    headers: Mapping[str, str], from_addr: str, subject: str, content_type: str
) -> MailKind:
    """Bounce and auto-reply detection (RFC 3834, RFC 3464). Neither kind is ever answered."""
    h = {name.lower(): value.strip() for name, value in headers.items()}
    local_part = from_addr.strip().strip("<>").partition("@")[0].lower()
    ctype = content_type.lower()
    if (
        ("multipart/report" in ctype and "delivery-status" in ctype)
        or local_part in {"mailer-daemon", "postmaster"}
        or h.get("return-path") == "<>"
    ):
        return "bounce"
    if (
        h.get("auto-submitted", "no").lower() != "no"
        or "x-autoreply" in h
        or "x-autorespond" in h
        or h.get("precedence", "").lower() in _BULK_PRECEDENCE
        or _OOO_SUBJECT_RE.search(subject)
    ):
        return "auto_reply"
    return "customer"


_AUTH_FAIL_RE = re.compile(r"\b(?:dmarc|spf|dkim)=(?:fail|softfail|permerror)\b", re.IGNORECASE)
_AUTH_PASS_RE = re.compile(r"\b(?:dmarc|dkim)=pass\b", re.IGNORECASE)


def sender_is_authentic(headers: Mapping[str, str]) -> bool:
    """False when the receiving server reports the From address failed SPF/DKIM/DMARC.

    shortcut: a server that adds no Authentication-Results header is trusted, require a pass
    if the inbox ever moves off Gmail-class hosting.
    """
    results = next((v for k, v in headers.items() if k.lower() == "authentication-results"), "")
    if not results or _AUTH_PASS_RE.search(results):
        return True
    return not _AUTH_FAIL_RE.search(results)


def mentions_address(text: str, address: str) -> bool:
    """The whole address, not a longer one that merely contains it."""
    pattern = rf"(?<![\w.+-]){re.escape(address)}(?![\w-])"
    return re.search(pattern, text, re.IGNORECASE) is not None


# "On Tue, 1 Dec 2026 at 10:00, Accounts <a@b.c> wrote:" - mail clients wrap it over up to 3 lines.
_WROTE_RE = re.compile(r"^On\b[^\n]*(?:\n[^\n]*){0,2}?\bwrote:[ \t]*$", re.MULTILINE)
_CUT_RE = re.compile(
    r"^(?:-{2,}\s*Original Message\s*-{2,}.*|-- |_{10,}\s*|From:[^\n]*\n(?:Sent|Date):.*)$",
    re.MULTILINE | re.IGNORECASE,
)


def strip_quoted_reply(body: str) -> str:
    """Keep only what the sender wrote now, so quoted text of ours is never classified as theirs."""
    text = _WROTE_RE.sub("", body.replace("\r\n", "\n"))
    cut = _CUT_RE.search(text)
    if cut:
        text = text[: cut.start()]
    return "\n".join(ln for ln in text.split("\n") if not ln.lstrip().startswith(">")).strip()


INVOICE_NUMBER_RE = re.compile(r"\bINV[\s#-]{0,3}(\d+)\b", re.IGNORECASE)


def extract_invoice_numbers(text: str) -> list[str]:
    """'inv 1004', 'INV1004', 'INV-1004' -> ['INV-1004'], in order, without duplicates."""
    return list(dict.fromkeys(f"INV-{m.group(1)}" for m in INVOICE_NUMBER_RE.finditer(text)))


_REFERENCE_WORD_RE = re.compile(r"\b(?:ref(?:erence)?|utr|txn|transaction)\b", re.IGNORECASE)
_REFERENCE_TOKEN_RE = re.compile(r"\b[A-Za-z0-9]{8,22}\b")


def extract_payment_reference(text: str) -> str | None:
    """'reference N123456789' -> 'N123456789': a mostly-numeric token after a reference word.""" ""
    for word in _REFERENCE_WORD_RE.finditer(text):
        for token in _REFERENCE_TOKEN_RE.findall(text[word.end() : word.end() + 40]):
            if sum(ch.isdigit() for ch in token) >= 6:
                return str(token)
    return None


_TOKEN_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no I, L, O, 0, 1
THREAD_TOKEN_RE = re.compile(rf"\[(AC-[{_TOKEN_ALPHABET}]{{6}})\]", re.IGNORECASE)


def make_thread_token() -> str:
    return "AC-" + "".join(secrets.choice(_TOKEN_ALPHABET) for _ in range(6))


def subject_with_token(subject: str, token: str) -> str:
    return f"{THREAD_TOKEN_RE.sub('', subject).strip()} [{token}]"


def find_thread_token(subject: str) -> str | None:
    match = THREAD_TOKEN_RE.search(subject)
    return match.group(1).upper() if match else None
