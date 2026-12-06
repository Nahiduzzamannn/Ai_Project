"""One shared password for the whole app (APP_PASSWORD in .env). With no password set, nothing is locked.

Logging in returns a signed token that expires after 30 days. Pages send it as `Authorization: Bearer ...`;
pictures and downloads, which cannot send headers, pass it as `?token=...`. Changing the password
signs everybody out. shortcut: one password and no user accounts; add real accounts when people need their own data.
"""

import hashlib
import hmac
import time

from fastapi import HTTPException, Request

from app.core.config import settings

TOKEN_SECONDS = 30 * 24 * 3600
MAX_WRONG, WRONG_WINDOW = 10, 300  # this many wrong passwords in five minutes pauses all logins
_wrong: list[float] = []


def _sign(expires: int) -> str:
    return hmac.new(settings.APP_PASSWORD.encode(), str(expires).encode(), hashlib.sha256).hexdigest()


def make_token() -> str:
    expires = int(time.time()) + TOKEN_SECONDS
    return f"{expires}.{_sign(expires)}"


def _valid(token: str | None) -> bool:
    try:
        expires, signature = (token or "").split(".")
        return int(expires) > time.time() and hmac.compare_digest(signature, _sign(int(expires)))
    except ValueError:
        return False


def is_logged_in(request: Request) -> bool:
    if not settings.APP_PASSWORD:
        return True
    header = request.headers.get("authorization", "")
    token = header[7:] if header[:7].lower() == "bearer " else request.query_params.get("token")
    return _valid(token)


def require_login(request: Request) -> None:
    if not is_logged_in(request):
        raise HTTPException(status_code=401, detail="Login required")


def check_password(given: str) -> str:
    """The token for the right password; HTTPException for a wrong one or when logins are paused."""
    if not settings.APP_PASSWORD:
        raise HTTPException(status_code=400, detail="No password is set on this server")
    now = time.monotonic()
    _wrong[:] = [t for t in _wrong if now - t < WRONG_WINDOW]
    if len(_wrong) >= MAX_WRONG:
        raise HTTPException(status_code=429, detail="Too many wrong passwords. Try again in a few minutes.")
    if not hmac.compare_digest(given.encode(), settings.APP_PASSWORD.encode()):
        _wrong.append(now)
        raise HTTPException(status_code=401, detail="Wrong password")
    return make_token()
