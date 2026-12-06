"""Login for the shared password (see app/core/auth.py)."""

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.core import auth
from app.core.config import settings

router = APIRouter()


class Login(BaseModel):
    password: str = Field(..., max_length=200)


@router.get("/auth/status")
def status(request: Request):
    return {"required": bool(settings.APP_PASSWORD), "ok": auth.is_logged_in(request)}


@router.post("/auth/login")
def login(body: Login):
    return {"token": auth.check_password(body.password)}
