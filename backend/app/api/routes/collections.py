"""Part B: reminders, inbox, conversations, Needs attention."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.api.deps import DbDep, SettingsDep, rate_limit
from app.schemas.collections import (
    CollectionsStatusOut,
    ConversationOut,
    ConversationSummaryOut,
    DraftUpdate,
    InboxCheckOut,
    ReminderPreviewList,
    ReviewItemOut,
    ReviewStatus,
    SendDraftRequest,
    SendRemindersRequest,
    SendRemindersResponse,
)
from app.services import collections_service as service

router = APIRouter(tags=["collections"])

IdPath = Annotated[str, Path(pattern=r"^[0-9a-f]{24}$")]


@router.post("/collections/reminders/preview")
async def preview_reminders(db: DbDep, settings: SettingsDep) -> ReminderPreviewList:
    return ReminderPreviewList(customers=await service.preview_reminders(db, settings))


@router.post(
    "/collections/reminders/send", dependencies=[Depends(rate_limit("reminders", limit=10))]
)
async def send_reminders(
    body: SendRemindersRequest, db: DbDep, settings: SettingsDep
) -> SendRemindersResponse:
    return await service.send_reminders(db, settings, body.customer_ids)


@router.post("/collections/inbox/check", dependencies=[Depends(rate_limit("inbox", limit=20))])
async def check_inbox(db: DbDep, settings: SettingsDep) -> InboxCheckOut:
    return await service.check_inbox(db, settings)


@router.get("/collections/status")
async def get_status(db: DbDep, settings: SettingsDep) -> CollectionsStatusOut:
    return await service.get_status(db, settings)


@router.get("/conversations")
async def list_conversations(db: DbDep) -> list[ConversationSummaryOut]:
    return await service.list_conversations(db)


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: IdPath, db: DbDep) -> ConversationOut:
    return await service.get_conversation(db, conversation_id)


@router.get("/needs-attention")
async def list_needs_attention(
    db: DbDep, status: ReviewStatus | None = "open"
) -> list[ReviewItemOut]:
    return await service.list_review_items(db, status)


@router.patch("/needs-attention/{item_id}")
async def update_draft(item_id: IdPath, body: DraftUpdate, db: DbDep) -> ReviewItemOut:
    return await service.update_draft(db, item_id, body.draft_text)


@router.post("/needs-attention/{item_id}/send")
async def send_draft(
    item_id: IdPath, body: SendDraftRequest, db: DbDep, settings: SettingsDep
) -> ReviewItemOut:
    return await service.send_item(db, settings, item_id, body.draft_text, body.override_validation)


@router.post("/needs-attention/{item_id}/dismiss")
async def dismiss(item_id: IdPath, db: DbDep) -> ReviewItemOut:
    return await service.dismiss_item(db, item_id)
