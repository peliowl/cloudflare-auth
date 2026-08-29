import json
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.responses import Response

import asgi
from core.context import read_request_info
from core.errors import DomainError
from core.settings import AppSettings
from auth.oauth_service import OAuthService
from auth.session_manager import SessionManager
from infrastructure.persistence.session_repository import SessionRepository
from infrastructure.persistence.security_state_repository import SecurityStateRepository
from users.repository import UserRepository
from users.login_history_repository import LoginHistoryRepository

oauth_router = APIRouter(prefix="/auth/oauth", tags=["oauth"])


@oauth_router.post("/exchange")
async def oauth_exchange(request: Request, env=asgi.env):
    """Exchange a one-time OAuth authorization code for JWT tokens.

    The OAuth callback stores tokens in KV under a short-lived code,
    and redirects the browser to the callback page with only the code.
    This endpoint lets the frontend exchange that code for the actual tokens,
    avoiding exposure of JWTs in URL query parameters.
    """
    body = await request.json()
    code = body.get("code")
    if not code:
        raise HTTPException(status_code=400, detail="缺少授权码")

    state_repo = SecurityStateRepository(env.DB)
    tokens = await state_repo.consume(
        purpose=SecurityStateRepository.PURPOSE_OAUTH_EXCHANGE,
        state_id=code,
    )
    if not tokens or "access_token" not in tokens or "refresh_token" not in tokens:
        raise HTTPException(status_code=400, detail="授权码无效或已过期")

    settings = AppSettings.from_env(env)
    response = Response(
        content=json.dumps({"success": True, "user_id": tokens.get("user_id")}),
        media_type="application/json",
    )
    common = {"secure": settings.cookie_secure, "httponly": True, "samesite": "lax", "path": "/"}
    response.set_cookie("access_token", tokens["access_token"], max_age=settings.access_token_ttl_minutes * 60, **common)
    response.set_cookie("refresh_token", tokens["refresh_token"], max_age=settings.refresh_token_ttl_minutes * 60, **common)
    return response


def _build_oauth_service(env) -> OAuthService:
    settings = AppSettings.from_env(env)
    repo = UserRepository(env.DB)
    sessions = SessionManager(repo, SessionRepository(env.DB), settings)
    states = SecurityStateRepository(env.DB)
    return OAuthService(env, repo, states, sessions, settings)


@oauth_router.get("/{provider}")
async def oauth_authorize(provider: str, request: Request, env=asgi.env):
    """Redirect user to OAuth provider authorization page."""
    if provider not in AppSettings.from_env(env).oauth_providers:
        raise HTTPException(status_code=400, detail="不支持的登录方式")

    service = _build_oauth_service(env)
    redirect_base = str(env.OAUTH_REDIRECT_BASE_URL).rstrip("/")
    redirect_uri = f"{redirect_base}/auth/oauth/callback/{provider}"

    authorization_url = await service.get_authorization_url(provider, redirect_uri)
    return RedirectResponse(url=authorization_url, status_code=302)


@oauth_router.get("/callback/{provider}")
async def oauth_callback(provider: str, request: Request, env=asgi.env):
    """Handle OAuth provider callback, exchange code for tokens."""
    if provider not in AppSettings.from_env(env).oauth_providers:
        return _error_redirect("unsupported_provider")

    code = request.query_params.get("code")
    state = request.query_params.get("state")
    error = request.query_params.get("error")

    # User denied authorization or provider returned error
    if error:
        return _error_redirect("access_denied")

    if not code or not state:
        return _error_redirect("invalid_request")

    service = _build_oauth_service(env)
    redirect_base = str(env.OAUTH_REDIRECT_BASE_URL).rstrip("/")
    redirect_uri = f"{redirect_base}/auth/oauth/callback/{provider}"

    try:
        tokens = await service.handle_callback(
            provider,
            code,
            state,
            redirect_uri,
            user_agent=request.headers.get("user-agent"),
            ip=request.headers.get("cf-connecting-ip"),
        )
    except DomainError as exc:
        return _error_redirect(exc.code)
    except Exception:
        return _error_redirect("oauth_failed")

    # Record OAuth login history
    try:
        info = read_request_info()
        await LoginHistoryRepository(env.DB).create_record(
            user_id=tokens["user_id"],
            action="login",
            method=f"oauth:{provider}",
            ip=info.get("ip"),
            country=info.get("country"),
            city=info.get("city"),
            region=info.get("region"),
            user_agent=info.get("user_agent"),
        )
    except Exception:
        pass

    exchange_code = await SecurityStateRepository(env.DB).create(
        purpose=SecurityStateRepository.PURPOSE_OAUTH_EXCHANGE,
        payload={
            "access_token": tokens["access_token"],
            "refresh_token": tokens["refresh_token"],
            "user_id": tokens["user_id"],
        },
        ttl_seconds=AppSettings.from_env(env).oauth_exchange_ttl_seconds,
    )
    params = urlencode({"code": exchange_code})
    return RedirectResponse(url=f"/oauth-callback.html?{params}", status_code=302)


def _error_redirect(code: str) -> RedirectResponse:
    return RedirectResponse(url=f"/login.html?error={urlencode({'code': code})}", status_code=302)
