"""FastAPI dependencies shared by the routes."""

from collections.abc import Callable
from datetime import date
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status

from app.core.config import Settings, get_settings
from app.core.security import rate_limiter, token_is_valid
from app.repositories.database import Database


def get_db(request: Request) -> Database:
    db: Database = request.app.state.db
    return db


def get_today(settings: Annotated[Settings, Depends(get_settings)]) -> date:
    return settings.today()


def require_auth(authorization: Annotated[str | None, Header()] = None) -> None:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token_is_valid(token):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Sign in to continue.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def rate_limit(name: str, limit: int, window_seconds: int = 60) -> Callable[[Request], None]:
    def check(request: Request) -> None:
        client = request.client.host if request.client else "unknown"
        if not rate_limiter.allow(f"{name}:{client}", limit, window_seconds):
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests. Try again in a minute."
            )

    return check


DbDep = Annotated[Database, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
TodayDep = Annotated[date, Depends(get_today)]
