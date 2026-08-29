import time
import uuid
from infrastructure.persistence.d1_utils import changes, to_py




class SessionRepository:
    def __init__(self, db):
        self.db = db

    async def create(
        self,
        *,
        session_id: str | None = None,
        user_id: str,
        token_family_id: str,
        refresh_token_hash: str,
        expires_at: int,
        user_agent: str | None = None,
        ip_hash: str | None = None,
    ) -> str:
        session_id = session_id or str(uuid.uuid4())
        await self.db.prepare(
            "INSERT INTO auth_sessions "
            "(id, user_id, token_family_id, refresh_token_hash, user_agent, ip_hash, "
            "created_at, last_used_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
        ).bind(
            session_id,
            user_id,
            token_family_id,
            refresh_token_hash,
            "" if user_agent is None else user_agent,
            "" if ip_hash is None else ip_hash,
            int(time.time()),
            int(time.time()),
            expires_at,
        ).run()
        return session_id

    async def get_active(self, session_id: str, user_id: str | None = None) -> dict | None:
        sql = (
            "SELECT id, user_id, token_family_id, expires_at FROM auth_sessions "
            "WHERE id = ? AND revoked_at IS NULL AND expires_at > ?"
        )
        result = await self.db.prepare(sql).bind(session_id, int(time.time())).first()
        row = to_py(result)
        if row and user_id and row.get("user_id") != user_id:
            return None
        return row

    async def find(self, session_id: str, refresh_token_hash: str) -> dict | None:
        result = await self.db.prepare(
            "SELECT id, user_id, token_family_id, revoked_at, expires_at "
            "FROM auth_sessions WHERE id = ? AND refresh_token_hash = ?"
        ).bind(session_id, refresh_token_hash).first()
        return to_py(result)

    async def rotate_generation(
        self,
        *,
        previous_session_id: str,
        previous_refresh_token_hash: str,
        session_id: str,
        refresh_token_hash: str,
        expires_at: int,
    ) -> bool:
        nonce = str(uuid.uuid4())
        now = int(time.time())
        results = await self.db.batch([
            self.db.prepare(
                "UPDATE auth_sessions SET revoked_at = ?, revoke_reason = 'rotated', "
                "rotation_nonce = ? "
                "WHERE id = ? AND refresh_token_hash = ? "
                "AND revoked_at IS NULL AND expires_at > ?"
            ).bind(now, nonce, previous_session_id, previous_refresh_token_hash, now),
            self.db.prepare(
                "INSERT INTO auth_sessions "
                "(id, user_id, token_family_id, refresh_token_hash, created_at, last_used_at, expires_at) "
                "SELECT ?, user_id, token_family_id, ?, ?, ?, ? "
                "FROM auth_sessions WHERE id = ? AND refresh_token_hash = ? AND rotation_nonce = ?"
            ).bind(
                session_id,
                refresh_token_hash,
                now,
                now,
                expires_at,
                previous_session_id,
                previous_refresh_token_hash,
                nonce,
            ),
        ])
        return changes(results[0]) == 1

    async def revoke_family(self, token_family_id: str, reason: str) -> None:
        now = int(time.time())
        await self.db.batch([
            self.db.prepare(
                "UPDATE auth_sessions SET revoked_at = ?, revoke_reason = ? "
                "WHERE token_family_id = ? AND revoked_at IS NULL"
            ).bind(now, reason, token_family_id),
        ])

    async def revoke_family_by_session(self, session_id: str, reason: str) -> None:
        row_result = await self.db.prepare(
            "SELECT token_family_id FROM auth_sessions WHERE id = ? LIMIT 1"
        ).bind(session_id).first()
        row = to_py(row_result)
        if row:
            await self.revoke_family(str(row["token_family_id"]), reason)
