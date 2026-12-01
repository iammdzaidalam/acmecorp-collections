from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import SettingsDep, rate_limit
from app.core.security import issue_token, password_matches
from app.schemas.base_data import LoginRequest, TokenResponse

router = APIRouter(tags=["auth"])


@router.post("/auth/login", dependencies=[Depends(rate_limit("login", limit=10))])
async def login(body: LoginRequest, settings: SettingsDep) -> TokenResponse:
    if not password_matches(body.password, settings.admin_password.get_secret_value()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong password.")
    token, expires_at = issue_token()
    return TokenResponse(token=token, expires_at=datetime.fromtimestamp(expires_at, UTC))
