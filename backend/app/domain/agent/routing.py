"""Auto-reply or Needs attention. Code decides; the LLM's opinion is one input among several."""

import re
from dataclasses import dataclass
from datetime import timedelta

from app.domain.agent.classification import Classification
from app.domain.agent.context import AgentContext
from app.domain.agent.mail_filter import extract_invoice_numbers

CONFIDENCE_THRESHOLD = 0.75
MAX_AUTO_REPLIES = 20  # per conversation per 24 hours; a loop guard, not a quota
MAX_PROMISE_DAYS = 30  # a later promised date is an extension request in disguise

AUTO_INTENTS = frozenset(
    {"balance_query", "payment_method_query", "tds_query", "paid_claim", "promise_to_pay", "thanks"}
)


def _net(words: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{words})\b", re.IGNORECASE)


# Applied to the customer's own text whatever the LLM said, riskiest first. A false hit only
# costs a human a glance; a miss could send an automatic answer to a dispute.
KEYWORD_NET: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "legal_threat",
        _net(
            r"legal\w*|lawyers?|attorneys?|solicitors?|courts?|sue|suing|lawsuit|litigation"
            r"|(?:formal|final) notice|consumer forum"
        ),
    ),
    (
        "dispute",
        _net(
            r"disput\w*|incorrect\w*|wrong\w*|overcharg\w*|damaged|defective|refund\w*"
            r"|credit note|never\s+(?:been\s+)?(?:received|delivered)|not\s+(?:been\s+)?delivered"
        ),
    ),
    (
        "extension_request",
        _net(
            r"extension\w*|extend\w*|more\s+(?:time|days|weeks|months)|instal{1,2}ments?"
            r"|defer\w*|delay\w*|postpon\w*|waive\w*|discount\w*|write[\s-]?off|concession"
            r"|grace period|can(?:no|['’]?)t pay|unable to pay"
        ),
    ),
)

REASON_LABELS: dict[str, str] = {
    "routine": "Routine question",
    "dispute": "Dispute",
    "extension_request": "Extension or concession request",
    "legal_threat": "Legal threat",
    "other_company": "Asks about another company",
    "foreign_invoice": "Invoice not on this account",
    "low_confidence": "Low confidence",
    "unclear": "Unclear request",
    "rate_limited": "Too many automatic replies",
    "unknown_sender": "Unknown sender",
    "unverified_sender": "Sender could not be verified",
    "promise_out_of_range": "Promised date needs review",
    "llm_unavailable": "AI unavailable",
    "validation_failed": "Draft failed validation",
    "bounce": "Email bounced",
    "thread_mismatch": "Reply on another customer's thread",
}


@dataclass(frozen=True, slots=True)
class Decision:
    auto_reply: bool
    reason: str  # a key of REASON_LABELS
    reason_detail: str  # for the person reviewing; never sent to the customer


def decide(
    classification: Classification, body_text: str, ctx: AgentContext, recent_auto_replies: int
) -> Decision:
    """A mixed email is routed by its riskiest part; an automatic reply needs every check to pass.

    `body_text` should be the new text only (strip_quoted_reply), or our own quoted wording
    would trip the keyword net.
    """
    intents = set(classification.intents)
    for reason, pattern in KEYWORD_NET:  # the three reason codes are also intent names
        hit = pattern.search(body_text)
        if hit:
            return Decision(False, reason, f'The email contains "{hit.group(0)}".')
        if reason in intents:
            return Decision(False, reason, f"Classified as {reason.replace('_', ' ')}.")

    # Checked before "other company": a wrong invoice number is the more exact thing to tell
    # the reviewer, and a model may flag it as another company's.
    mentioned = {*classification.mentioned_invoice_numbers, *extract_invoice_numbers(body_text)}
    foreign = sorted(mentioned - ctx.invoice_numbers)
    if foreign:
        return Decision(
            False,
            "foreign_invoice",
            f"{', '.join(foreign)} is not an open invoice of {ctx.customer.name}.",
        )

    if classification.mentions_other_company or "other_company_query" in intents:
        return Decision(False, "other_company", "The email asks about another company.")

    if classification.confidence < CONFIDENCE_THRESHOLD:
        detail = f"Classifier confidence {classification.confidence:.2f} is below 0.75."
        return Decision(False, "low_confidence", detail)

    not_routine = sorted(intents - AUTO_INTENTS)
    if not_routine:
        return Decision(False, "unclear", "The request is not one the agent answers on its own.")

    if recent_auto_replies >= MAX_AUTO_REPLIES:
        detail = f"{recent_auto_replies} automatic replies on this conversation in 24 hours."
        return Decision(False, "rate_limited", detail)

    promised = classification.promised_date if "promise_to_pay" in intents else None
    if promised and not ctx.today <= promised <= ctx.today + timedelta(days=MAX_PROMISE_DAYS):
        return Decision(
            False,
            "promise_out_of_range",
            f"The customer gave {promised.isoformat()} as a payment date, which is in the past "
            f"or more than {MAX_PROMISE_DAYS} days away. Reminders were not paused.",
        )

    return Decision(True, "routine", "Routine question, confident classification.")
