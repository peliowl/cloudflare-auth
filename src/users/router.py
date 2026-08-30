from fastapi import APIRouter, Depends, HTTPException, Query, Request

import asgi
from auth.dependencies import get_current_user
from auth.models import UserResponse, GeoResponse, UserDetailResponse, SetPasswordRequest, OAuthAccountInfo, LoginHistoryResponse, LoginHistoryRecord
from core.context import read_request_info
from core.password import PasswordHasher
from core.settings import AppSettings
from users.repository import UserRepository
from users.login_history_repository import LoginHistoryRepository

users_router = APIRouter(prefix="/users", tags=["users"])


@users_router.get("/me", response_model=UserResponse)
async def get_me(current_user: dict = Depends(get_current_user), env=asgi.env):
    """获取当前用户基本信息（用户名、邮箱、角色、注册时间）"""
    repo = UserRepository(env.DB)
    user = await repo.get_by_id(current_user["id"])
    if not user:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="用户不存在")
    return UserResponse(
        id=user["id"],
        username=user["username"],
        email=user["email"],
        role=user["role"],
        created_at=user["created_at"],
    )


@users_router.get("/me/geo", response_model=GeoResponse)
async def get_my_geo(request: Request, current_user: dict = Depends(get_current_user), env=asgi.env):
    """获取当前用户的 IP 地址和地理位置信息"""
    ip = request.headers.get("cf-connecting-ip", "unknown")

    info = read_request_info()

    country = info.get("country")
    city = info.get("city")
    region = info.get("region")
    latitude = None
    longitude = None
    timezone = None

    return GeoResponse(
        ip=ip,
        country=country,
        city=city,
        region=region,
        latitude=latitude,
        longitude=longitude,
        timezone=timezone,
    )


@users_router.get("/me/detail", response_model=UserDetailResponse)
async def get_my_detail(current_user: dict = Depends(get_current_user), env=asgi.env):
    """获取当前用户详细信息，包括是否已设置密码和关联的 OAuth 账号列表"""
    repo = UserRepository(env.DB)
    user = await repo.get_by_id(current_user["id"])
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")

    oauth_accounts_raw = await repo.get_oauth_accounts_by_user(current_user["id"])
    oauth_accounts = [
        OAuthAccountInfo(
            provider=oa.get("provider", ""),
            provider_user_id=oa.get("provider_user_id", ""),
            provider_username=oa.get("provider_username"),
            provider_email=oa.get("provider_email"),
            provider_name=oa.get("provider_name"),
            provider_avatar_url=oa.get("provider_avatar_url"),
            created_at=oa.get("created_at", ""),
        )
        for oa in oauth_accounts_raw
    ]

    return UserDetailResponse(
        id=user["id"],
        username=user["username"],
        email=user["email"],
        role=user["role"],
        created_at=user["created_at"],
        has_password=bool(user.get("password_hash")),
        oauth_accounts=oauth_accounts,
    )


@users_router.put("/me/password")
async def set_password(body: SetPasswordRequest, current_user: dict = Depends(get_current_user), env=asgi.env):
    """OAuth 用户设置密码，仅允许当前未设置密码的用户调用"""
    repo = UserRepository(env.DB)
    user = await repo.get_by_id(current_user["id"])
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")

    if user.get("password_hash"):
        raise HTTPException(status_code=409, detail="密码已设置，不可重复操作")

    password_hash = PasswordHasher.hash_password(body.password, AppSettings.from_env(env).password_iterations)
    await repo.update_password(current_user["id"], password_hash)
    return {"detail": "密码设置成功"}


@users_router.get("/me/login-history", response_model=LoginHistoryResponse)
async def get_my_login_history(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
    env=asgi.env,
):
    """获取当前用户的登录历史记录，支持分页查询"""
    history_repo = LoginHistoryRepository(env.DB)
    records_raw = await history_repo.get_by_user(current_user["id"], page, page_size)
    total = await history_repo.count_by_user(current_user["id"])
    records = [
        LoginHistoryRecord(
            id=r.get("id", ""),
            action=r.get("action", ""),
            method=r.get("method"),
            ip=r.get("ip"),
            country=r.get("country"),
            city=r.get("city"),
            region=r.get("region"),
            user_agent=r.get("user_agent"),
            created_at=r.get("created_at", ""),
        )
        for r in records_raw
    ]
    return LoginHistoryResponse(records=records, total=total, page=page, page_size=page_size)
