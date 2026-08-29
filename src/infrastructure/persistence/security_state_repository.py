import json
import time
import uuid
from infrastructure.persistence.d1_utils import changes, to_py


class SecurityStateRepository:
    PURPOSE_OAUTH_STATE = "oauth_state"
    PURPOSE_OAUTH_EXCHANGE = "oauth_exchange"

    def __init__(self, db):
        self.db = db

    async def create(
        self, *, purpose: str, payload: dict, ttl_seconds: int, provider: str | None = None
    ) -> str:
        state_id = str(uuid.uuid4())
        now = int(time.time())
        await self.db.prepare(
            "INSERT INTO security_states "
            "(id, purpose, provider, payload, created_at, expires_at, consumed_at) "
            "VALUES (?, ?, ?, ?, ?, ?, NULL)"
        ).bind(
            state_id,
            purpose,
            provider or "",
            json.dumps(payload, separators=(",", ":"), sort_keys=True),
            now,
            now + ttl_seconds,
        ).run()
        return state_id

    async def consume(
        self, *, purpose: str, state_id: str, provider: str | None = None
    ) -> dict | None:
        result = await self.db.prepare(
            "UPDATE security_states SET consumed_at = ? "
            "WHERE id = ? AND purpose = ? AND provider = ? "
            "AND consumed_at IS NULL AND expires_at > ?"
        ).bind(
            int(time.time()),
            state_id,
            purpose,
            provider or "",
            int(time.time()),
        ).run()
        if changes(result) != 1:
            return None
        selected = await self.db.prepare(
            "SELECT payload FROM security_states WHERE id = ? AND purpose = ?"
        ).bind(state_id, purpose).first()
        row = to_py(selected)
        if not row:
            return None
        try:
            return json.loads(str(row.get("payload")))
        except (TypeError, ValueError, json.JSONDecodeError):
            return None
