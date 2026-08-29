import hashlib
import time
import uuid

from core.errors import InvalidToken
from core.jwt_utils import JWTUtil, JWTError, JWTExpiredError
from core.settings import AppSettings


class SessionManager:
    def __init__(self, user_repo, session_repo, settings: AppSettings):
        self.user_repo = user_repo
        self.session_repo = session_repo
        self.settings = settings

    async def issue(
        self,
        user: dict,
        *,
        user_agent: str | None = None,
        ip: str | None = None,
    ) -> dict:
        family_id = str(uuid.uuid4())
        session_id = str(uuid.uuid4())
        now = int(time.time())
        refresh_expires_at = now + self.settings.refresh_token_ttl_minutes * 60

        claims = self._claims(user)
        refresh_token = JWTUtil.create_token(
            {**claims, "type": "refresh", "sid": session_id, "family": family_id},
            self.settings.jwt_secret,
            self.settings.refresh_token_ttl_minutes,
            issuer=self.settings.jwt_issuer,
            audience=self.settings.jwt_audience,
        )
        access_token = JWTUtil.create_token(
            {**claims, "type": "access", "sid": session_id, "family": family_id},
            self.settings.jwt_secret,
            self.settings.access_token_ttl_minutes,
            issuer=self.settings.jwt_issuer,
            audience=self.settings.jwt_audience,
        )
        await self.session_repo.create(
            session_id=session_id,
            user_id=str(user["id"]),
            token_family_id=family_id,
            refresh_token_hash=self._hash(refresh_token),
            expires_at=refresh_expires_at,
            user_agent=user_agent,
            ip_hash=self._hash(ip) if ip else None,
        )
        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "user_id": str(user["id"]),
        }

    async def rotate(self, refresh_token: str) -> dict:
        try:
            payload = JWTUtil.decode_token(
                refresh_token,
                self.settings.jwt_secret,
                expected_type="refresh",
                issuer=self.settings.jwt_issuer,
                audience=self.settings.jwt_audience,
            )
        except (JWTError, JWTExpiredError) as exc:
            raise InvalidToken("刷新令牌无效") from exc

        session_id = payload.get("sid")
        family_id = payload.get("family")
        if not session_id or not family_id:
            raise InvalidToken()

        user = await self.user_repo.get_by_id(payload.get("sub"))
        if not user:
            raise InvalidToken()

        token_hash = self._hash(refresh_token)
        new_session_id = str(uuid.uuid4())
        remaining_seconds = max(int(payload.get("exp", 0)) - int(time.time()), 60)
        claims = {
            **self._claims(user),
            "sid": new_session_id,
            "family": family_id,
        }
        new_refresh_token = JWTUtil.create_token(
            {**claims, "type": "refresh"},
            self.settings.jwt_secret,
            max(remaining_seconds // 60, 1),
            issuer=self.settings.jwt_issuer,
            audience=self.settings.jwt_audience,
        )
        access_token = JWTUtil.create_token(
            {**claims, "type": "access"},
            self.settings.jwt_secret,
            self.settings.access_token_ttl_minutes,
            issuer=self.settings.jwt_issuer,
            audience=self.settings.jwt_audience,
        )

        rotated = await self.session_repo.rotate_generation(
            previous_session_id=str(session_id),
            previous_refresh_token_hash=token_hash,
            session_id=new_session_id,
            refresh_token_hash=self._hash(new_refresh_token),
            expires_at=int(payload.get("exp", time.time())),
        )
        if not rotated:
            previous = await self.session_repo.find(str(session_id), token_hash)
            if previous:
                await self.session_repo.revoke_family(
                    str(previous["token_family_id"]), "refresh_reuse"
                )
            raise InvalidToken()

        return {
            "access_token": access_token,
            "refresh_token": new_refresh_token,
            "token_type": "bearer",
            "user_id": str(user["id"]),
        }

    async def revoke_by_access_payload(self, payload: dict) -> None:
        session_id = payload.get("sid")
        if session_id:
            await self.session_repo.revoke_family_by_session(str(session_id), "logout")

    @staticmethod
    def _claims(user: dict) -> dict:
        return {"sub": str(user["id"]), "username": user["username"], "role": user["role"]}

    @staticmethod
    def _hash(value: str | None) -> str:
        return hashlib.sha256((value or "").encode("utf-8")).hexdigest()
