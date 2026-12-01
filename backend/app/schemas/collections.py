from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field

from app.schemas.common import CustomerId, RequestModel, ResponseModel

MessageKind = Literal["reminder", "customer", "agent_reply", "human_reply", "auto_reply", "bounce"]
ReviewStatus = Literal["open", "sent", "dismissed"]
MAX_DRAFT_CHARS = 10_000


class ReminderInvoiceOut(ResponseModel):
    invoice_number: str
    balance_due: Decimal
    due_date: date
    days_overdue: int


class ReminderPreviewOut(ResponseModel):
    customer_id: str
    customer_name: str
    contact_email: str
    currency: str
    sendable: bool
    skip_reason: str | None
    invoices: list[ReminderInvoiceOut]
    total: Decimal
    subject: str
    body: str


class ReminderPreviewList(ResponseModel):
    customers: list[ReminderPreviewOut]


class SendRemindersRequest(RequestModel):
    customer_ids: list[CustomerId] = Field(min_length=1, max_length=50)


class ReminderSent(ResponseModel):
    customer_id: str
    conversation_id: str


class ReminderSkipped(ResponseModel):
    customer_id: str
    reason: str


class SendRemindersResponse(ResponseModel):
    sent: list[ReminderSent]
    skipped: list[ReminderSkipped]


class InboxCheckOut(ResponseModel):
    fetched: int = 0
    auto_replied: int = 0
    needs_attention: int = 0
    ignored: int = 0


class CollectionsStatusOut(ResponseModel):
    mail_configured: bool
    llm_provider: str
    poll_seconds: int
    last_poll_at: datetime | None
    last_error: str | None
    today: date  # the date the app works with: APP_TODAY, or the real date in Asia/Kolkata


class MessageOut(ResponseModel):
    id: str
    direction: Literal["in", "out"]
    kind: MessageKind
    from_addr: str
    to_addr: str
    subject: str
    body_text: str
    sent_at: datetime
    intent: str | None


class ConversationSummaryOut(ResponseModel):
    id: str
    customer_id: str | None
    customer_name: str | None
    subject: str
    status: Literal["open", "needs_attention"]
    last_message_at: datetime
    message_count: int
    open_review_items: int


class ConversationOut(ConversationSummaryOut):
    messages: list[MessageOut]


class InboundOut(ResponseModel):
    from_addr: str
    subject: str
    body_text: str
    received_at: datetime


class ReviewItemOut(ResponseModel):
    id: str
    conversation_id: str
    customer_id: str | None
    customer_name: str | None
    reason: str
    reason_detail: str
    inbound: InboundOut | None
    draft_text: str
    validation_errors: list[str]
    status: ReviewStatus
    created_at: datetime


class DraftUpdate(RequestModel):
    draft_text: str = Field(max_length=MAX_DRAFT_CHARS)


class SendDraftRequest(RequestModel):
    draft_text: str = Field(min_length=1, max_length=MAX_DRAFT_CHARS)
    override_validation: bool = False
