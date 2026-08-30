from fastapi import Depends, HTTPException, Request

import asgi
from core.errors import InvalidToken
from core.jwt_utils import JWTUtil, JWTError, JWTExpiredError
from core.settings import AppSettings
from infrastructure.persistence.session_repository import SessionRepository


async def get_current_user(request: Request, env=asgi.env) -> dict:
    """Accept an in-memory bearer token or the HttpOnly browser session cookie."""
    auth_header = request.headers.get("authorization")
    token = auth_header[7:] if auth_header and auth_header.startswith("Bearer ") else request.cookies.get("access_token")
    if not token:
        raise HTTPException(status_code=401, detail="未提供认证令牌")

    settings = AppSettings.from_env(env)
    try:
        payload = JWTUtil.decode_token(
            token,
            settings.jwt_secret,
            expected_type="access",
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
        )
    except JWTExpiredError:
        raise HTTPException(status_code=401, detail="令牌已过期")
    except JWTError:
        raise HTTPException(status_code=401, detail="令牌无效")

    sid = payload.get("sid")
    if not sid:
        raise InvalidToken()
    active = await SessionRepository(env.DB).get_active(str(sid), str(payload.get("sub")))
    if not active:
        raise HTTPException(status_code=401, detail="会话已失效")

    return {
        "id": payload.get("sub"),
        "username": payload.get("username"),
        "role": payload.get("role"),
        "token": token,
        "payload": payload,
    }


async def get_current_user_or_none(request: Request, env=asgi.env) -> dict | None:
    """Resolve the browser user for page redirects without exposing auth errors."""
    try:
        return await get_current_user(request, env)
    except (HTTPException, InvalidToken):
        return None


def require_role(required_role: str):
    """Factory that returns a dependency verifying the user has the required role."""
    async def role_checker(current_user: dict = Depends(get_current_user)) -> dict:
        if current_user.get("role") != required_role:
            raise HTTPException(status_code=403, detail="权限不足")
        return current_user
    return role_checker
