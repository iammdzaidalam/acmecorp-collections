"""Application factory: wiring only. Rules live in services and domain."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.deps import require_auth
from app.api.routes import auth, base_data, collections, reconciliation
from app.core.config import get_settings
from app.core.errors import AppError
from app.jobs import poller
from app.repositories import database
from app.services import seed_service

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    client, db = await database.connect(settings.mongodb_uri, settings.mongodb_db)
    await database.ensure_indexes(db)
    await seed_service.seed_if_empty(db, settings.data_dir)
    app.state.db = db
    app.state.client = client
    polling = asyncio.create_task(poller.run(db, settings))
    yield
    polling.cancel()
    await client.close()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="AcmeCorp collections and reconciliation API", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.csv(settings.cors_origins),
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse({"detail": exc.detail, **exc.extra}, status_code=exc.status_code)

    public = APIRouter(prefix="/api/v1")
    public.include_router(auth.router)

    @public.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    protected = APIRouter(prefix="/api/v1", dependencies=[Depends(require_auth)])
    protected.include_router(base_data.router)
    protected.include_router(collections.router)
    protected.include_router(reconciliation.router)

    app.include_router(public)
    app.include_router(protected)
    return app


app = create_app()
