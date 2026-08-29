from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

import asgi
from auth.dependencies import get_current_user
from auth.email_verification_service import EmailVerificationService
from auth.models import (
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    SendVerificationCodeRequest,
    TokenResponse,
    UserResponse,
)
from auth.service import AuthService
from auth.email_verification_service import EmailVerificationService
from auth.session_manager import SessionManager
from core.context import read_request_info
from core.settings import AppSettings
from infrastructure.persistence.session_repository import SessionRepository
from users.repository import UserRepository
from users.login_history_repository import LoginHistoryRepository

auth_router = APIRouter(prefix="/auth", tags=["auth"])


def _build_service(env) -> AuthService:
    settings = AppSettings.from_env(env)
    repo = UserRepository(env.DB)
    sessions = SessionManager(repo, SessionRepository(env.DB), settings)
    return AuthService(repo, sessions, settings)


def _set_session_cookies(response: Response, tokens: dict, settings: AppSettings) -> None:
    common = {"secure": settings.cookie_secure, "httponly": True, "samesite": "lax", "path": "/"}
    response.set_cookie("access_token", tokens["access_token"], max_age=settings.access_token_ttl_minutes * 60, **common)
    response.set_cookie("refresh_token", tokens["refresh_token"], max_age=settings.refresh_token_ttl_minutes * 60, **common)


def _clear_session_cookies(response: Response, settings: AppSettings) -> None:
    kwargs = {"secure": settings.cookie_secure, "httponly": True, "samesite": "lax", "path": "/", "expires": 0}
    response.delete_cookie("access_token", **kwargs)
    response.delete_cookie("refresh_token", **kwargs)


async def _record_history(env, user_id: str, action: str, method: str | None) -> None:
    try:
        info = read_request_info()
        await LoginHistoryRepository(env.DB).create_record(
            user_id=user_id,
            action=action,
            method=method,
            ip=info.get("ip"),
            country=info.get("country"),
            city=info.get("city"),
            region=info.get("region"),
            user_agent=info.get("user_agent"),
        )
    except Exception:
        pass


@auth_router.post("/register", response_model=UserResponse)
async def register(body: RegisterRequest, env=asgi.env):
    # Verify email code first
    ev_service = EmailVerificationService(env, AppSettings.from_env(env))
    valid = await ev_service.verify_and_consume(body.email, body.verification_code)
    if not valid:
        raise HTTPException(status_code=400, detail="验证码无效或已过期")

    service = _build_service(env)
    user = await service.register(body.username, body.email, body.password)
    return user


@auth_router.post("/send-verification-code")
async def send_verification_code(body: SendVerificationCodeRequest, request: Request, env=asgi.env):
    ip = request.headers.get("cf-connecting-ip")
    ev_service = EmailVerificationService(env, AppSettings.from_env(env))
    await ev_service.send_verification_code(body.email, body.turnstile_token, ip)
    return {"detail": "验证码已发送"}


@auth_router.get("/config")
async def get_config(env=asgi.env):
    return {"turnstile_site_key": str(env.TURNSTILE_SITE_KEY)}


@auth_router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, request: Request, response: Response, env=asgi.env):
    service = _build_service(env)
    tokens = await service.login(
        body.email,
        body.password,
        {
            **read_request_info(),
            "ip": request.headers.get("cf-connecting-ip"),
        },
    )
    # Record login history
    _set_session_cookies(response, tokens, AppSettings.from_env(env))
    await _record_history(env, tokens["user_id"], "login", "password")
    return tokens


@auth_router.post("/refresh", response_model=TokenResponse)
async def refresh(request: Request, response: Response, body: RefreshRequest | None = None, env=asgi.env):
    refresh_token = (body.refresh_token if body else None) or request.cookies.get("refresh_token")
    if not refresh_token:
        raise HTTPException(status_code=401, detail="未提供刷新令牌")
    service = _build_service(env)
    tokens = await service.session_manager.rotate(refresh_token)
    _set_session_cookies(response, tokens, AppSettings.from_env(env))
    return tokens


@auth_router.post("/logout")
async def logout(
    response: Response,
    env=asgi.env,
    current_user: dict = Depends(get_current_user),
):
    service = _build_service(env)
    await service.session_manager.revoke_by_access_payload(current_user["payload"])
    _clear_session_cookies(response, AppSettings.from_env(env))
    await _record_history(env, current_user["id"], "logout", None)
    return {"detail": "已成功注销"}
