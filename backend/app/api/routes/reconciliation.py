"""Part C: upload a statement, review suggestions, apply payments."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, UploadFile

from app.api.deps import DbDep, rate_limit
from app.core.errors import RuleViolation
from app.schemas.reconciliation import (
    ApproveRequest,
    CandidateOut,
    RowOut,
    StatementOut,
    StatementSummaryOut,
)
from app.services import reconciliation_service as service

router = APIRouter(prefix="/reconciliation", tags=["reconciliation"])

IdPath = Annotated[str, Path(pattern=r"^[0-9a-f]{24}$")]


@router.post("/statements", dependencies=[Depends(rate_limit("upload", limit=20))])
async def upload_statement(file: UploadFile, db: DbDep) -> StatementOut:
    name = file.filename or "statement.csv"
    if not name.lower().endswith(".csv"):
        raise RuleViolation("Upload a .csv file.")
    # Read one byte past the cap so an oversized file is rejected without loading all of it.
    content = await file.read(service.MAX_UPLOAD_BYTES + 1)
    return await service.upload_statement(db, name, content)


@router.get("/statements")
async def list_statements(db: DbDep) -> list[StatementSummaryOut]:
    return await service.list_statements(db)


@router.get("/statements/{statement_id}")
async def get_statement(statement_id: IdPath, db: DbDep) -> StatementOut:
    return await service.get_statement(db, statement_id)


@router.get("/rows/{row_id}/candidates")
async def list_candidates(row_id: IdPath, db: DbDep) -> list[CandidateOut]:
    return await service.list_candidates(db, row_id)


@router.post("/rows/{row_id}/approve")
async def approve_row(row_id: IdPath, body: ApproveRequest, db: DbDep) -> RowOut:
    return await service.approve_row(db, row_id, body.allocations)


@router.post("/rows/{row_id}/reject")
async def reject_row(row_id: IdPath, db: DbDep) -> RowOut:
    return await service.reject_row(db, row_id)
