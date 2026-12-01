"""What the LLM may return: intents and extracted entities. Never figures for the reply."""

import re
from datetime import date
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator

Intent = Literal[
    "balance_query",
    "payment_method_query",
    "tds_query",
    "paid_claim",
    "promise_to_pay",
    "thanks",
    "extension_request",
    "dispute",
    "legal_threat",
    "other_company_query",
    "other",
]


class Classification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intents: list[Intent] = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    mentioned_invoice_numbers: list[str]
    promised_date: date | None
    payment_reference: str | None
    mentions_other_company: bool
    opening: str

    @field_validator("mentioned_invoice_numbers")
    @classmethod
    def _normalise_invoice_numbers(cls, value: list[str]) -> list[str]:
        """'inv 1004', '1004', 'INV-1004' -> 'INV-1004'; anything without digits is dropped."""
        digits = (re.search(r"\d+", item) for item in value)
        return list(dict.fromkeys(f"INV-{m.group(0)}" for m in digits if m))


# Hand-written rather than model_json_schema(): strict structured output accepts only a small
# subset of JSON Schema (no minItems/minimum/format), and pydantic enforces the rest on parse.
CLASSIFICATION_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "intents": {
            "type": "array",
            "items": {"type": "string", "enum": list(get_args(Intent))},
            "description": "Every intent present in the email; at least one.",
        },
        "confidence": {"type": "number", "description": "0 to 1."},
        "mentioned_invoice_numbers": {"type": "array", "items": {"type": "string"}},
        "promised_date": {
            "type": ["string", "null"],
            "description": "YYYY-MM-DD the customer says they will pay on, else null.",
        },
        "payment_reference": {
            "type": ["string", "null"],
            "description": "Bank/UTR reference the customer quotes for a payment, else null.",
        },
        "mentions_other_company": {"type": "boolean"},
        "opening": {
            "type": "string",
            "description": "One or two sentences of acknowledgement. No facts.",
        },
    },
    "required": [
        "intents",
        "confidence",
        "mentioned_invoice_numbers",
        "promised_date",
        "payment_reference",
        "mentions_other_company",
        "opening",
    ],
    "additionalProperties": False,
}
