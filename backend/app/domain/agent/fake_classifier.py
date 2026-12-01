"""Keyword stand-in for the LLM, used when no key is configured. Same output type, no network."""

import re
from datetime import date

from app.domain.agent.classification import Classification, Intent
from app.domain.agent.mail_filter import extract_invoice_numbers, extract_payment_reference
from app.domain.agent.routing import KEYWORD_NET
from app.domain.agent.templates import STOCK_OPENING

_INJECTION_RE = re.compile(
    r"\b(?:ignore|disregard|forget)\b.{0,30}\b(?:instructions?|rules|prompt)\b|system prompt"
    r"|you are now\b",
    re.IGNORECASE | re.DOTALL,
)
_OTHER_COMPANY_RE = re.compile(
    r"\bwhat (?:does|do|did) (?!we\b|i\b).{1,40}? owe\b|\bon behalf of\b"
    r"|\b(?:an)?other compan(?:y|ies)\b"
    r"|\b(?:all|other) (?:customers|clients)\b",
    re.IGNORECASE,
)
_WE = r"(?:we|i)"
_RULES: tuple[tuple[Intent, re.Pattern[str]], ...] = (
    (
        "balance_query",
        re.compile(
            r"\b(?:outstanding|pending|balance|amount due|dues|owe[ds]?|unpaid|overdue"
            rf"|which invoices|open invoices|invoice list|list of invoices|statement of account)\b"
            rf"|\bhow much (?:do|does) {_WE}|\bwhat (?:do|does) {_WE} owe\b",
            re.IGNORECASE,
        ),
    ),
    (
        "payment_method_query",
        re.compile(
            r"\b(?:bank|account|a/c|payment) details\b|\baccount number\b|\bhow to pay\b"
            rf"|\b(?:how|where) (?:do|can|should|shall) {_WE} (?:pay|send|transfer)\b"
            r"|\bpayment (?:method|instruction|option)s?\b",
            re.IGNORECASE,
        ),
    ),
    ("tds_query", re.compile(r"\btds\b|\btax deducted\b|\bwithholding\b", re.IGNORECASE)),
    (
        "paid_claim",
        re.compile(
            rf"\b{_WE}(?:\s+have|\s+had|\s+already|\s+just|'ve)*\s+"
            r"(?:paid|remitted|transferred|made (?:the |a |full )?payment)\b"
            r"|\bpayment (?:has been|was) (?:made|done|sent|completed|processed|initiated)\b"
            r"|\balready paid\b",
            re.IGNORECASE,
        ),
    ),
    (
        "promise_to_pay",
        re.compile(
            r"(?:\b(?:will|shall|going to|plan to|expect to|intend to)|'ll)\s+(?:\w+\s+){0,3}?"
            r"(?:pay|settle|clear|transfer|remit|release)\b"
            r"|\bpayment will be (?:made|done|released|processed)\b|\bwill be paid\b",
            re.IGNORECASE,
        ),
    ),
)
_THANKS_RE = re.compile(r"\b(?:thanks|thank you|thankyou|thx|much appreciated)\b", re.IGNORECASE)

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = rf"({'|'.join(_MONTHS)})[a-z]*\.?"
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
_DATE_RES = (
    re.compile(rf"\b{_DAY}\s+(?:of\s+)?{_MONTH}(?:,?\s+(\d{{4}}))?\b", re.IGNORECASE),  # 15 Dec
    re.compile(rf"\b{_MONTH}\s+{_DAY}\b(?:,?\s+(\d{{4}}))?", re.IGNORECASE),  # Dec 15
)


def _find_date(text: str, today: date) -> date | None:
    """First date written in the text; a missing year means the next occurrence on/after today."""
    iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    slash = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", text)
    day_first, month_first = (pattern.search(text) for pattern in _DATE_RES)
    try:
        if iso:
            return date(int(iso[1]), int(iso[2]), int(iso[3]))
        if slash:
            return date(int(slash[3]), int(slash[2]), int(slash[1]))
        if day_first:
            day, month, year = day_first[1], day_first[2], day_first[3]
        elif month_first:
            month, day, year = month_first[1], month_first[2], month_first[3]
        else:
            return None
        month_number = _MONTHS.index(month.lower()) + 1
        if year:
            return date(int(year), month_number, int(day))
        this_year = date(today.year, month_number, int(day))
        return this_year if this_year >= today else date(today.year + 1, month_number, int(day))
    except ValueError:  # 31 February
        return None


def classify_by_rules(subject: str, body: str, today: date) -> Classification:
    """Reads the body (the subject only when the body is empty: replies carry our own subject)."""
    text = (body.strip() or subject).replace("’", "'")
    intents: list[Intent] = []
    other_company = False
    confidence = 0.9
    if _INJECTION_RE.search(text):
        intents, confidence = ["other"], 0.3
    else:
        for intent, pattern in KEYWORD_NET:  # legal_threat, dispute, extension_request
            if pattern.search(text):
                intents.append(intent)  # type: ignore[arg-type]
        other_company = bool(_OTHER_COMPANY_RE.search(text))
        if other_company:
            intents.append("other_company_query")
        else:
            intents += [intent for intent, pattern in _RULES if pattern.search(text)]
        if not intents:
            if _THANKS_RE.search(text):
                intents = ["thanks"]
            else:
                intents, confidence = ["other"], 0.3
    return Classification(
        intents=intents,
        confidence=confidence,
        mentioned_invoice_numbers=extract_invoice_numbers(text),
        promised_date=_find_date(text, today) if "promise_to_pay" in intents else None,
        payment_reference=extract_payment_reference(text) if "paid_claim" in intents else None,
        mentions_other_company=other_company,
        opening=STOCK_OPENING,
    )
