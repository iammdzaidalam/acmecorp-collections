"""Admin login: the password is exchanged for a signed, expiring token. No user store."""

import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque

TOKEN_TTL_SECONDS = 12 * 60 * 60
# Per-process key: restarting the back end signs everyone out, which is fine for one admin.
_SIGNING_KEY = secrets.token_bytes(32)


def _sign(expires_at: int) -> str:
    return hmac.new(_SIGNING_KEY, str(expires_at).encode(), hashlib.sha256).hexdigest()


def password_matches(given: str, expected: str) -> bool:
    return hmac.compare_digest(given.encode(), expected.encode())


def issue_token() -> tuple[str, int]:
    expires_at = int(time.time()) + TOKEN_TTL_SECONDS
    return f"{expires_at}.{_sign(expires_at)}", expires_at


def token_is_valid(token: str) -> bool:
    expires_raw, _, signature = token.partition(".")
    if not (expires_raw.isascii() and expires_raw.isdecimal()):
        return False
    if int(expires_raw) < time.time():
        return False
    return hmac.compare_digest(signature.encode(), _sign(int(expires_raw)).encode())


class RateLimiter:
    """Sliding window per key, in memory.

    shortcut: per-process state, move to Redis when there is more than one worker.
    """

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, limit: int, window_seconds: int) -> bool:
        now = time.monotonic()
        if len(self._hits) > 10_000:  # many source addresses must not grow this without limit
            for stale in [k for k, v in self._hits.items() if not v or v[-1] <= now - 3600]:
                del self._hits[stale]
        hits = self._hits[key]
        while hits and hits[0] <= now - window_seconds:
            hits.popleft()
        if len(hits) >= limit:
            return False
        hits.append(now)
        return True


rate_limiter = RateLimiter()
