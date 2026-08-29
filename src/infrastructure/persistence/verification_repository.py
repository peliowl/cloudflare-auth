import hashlib
import time
import uuid
from infrastructure.persistence.d1_utils import changes, to_py


class VerificationRepository:
    def __init__(self, db):
        self.db = db

    @staticmethod
    def hash_code(code: str) -> str:
        return hashlib.sha256(code.encode("utf-8")).hexdigest()

    async def consume_send_slot(self, *, email: str, ip_hash: str, limit_per_hour: int = 5) -> bool:
        now = int(time.time())
        result = await self.db.prepare(
            "INSERT INTO rate_limit_buckets (bucket_key, count, window_start, reset_at) "
            "VALUES (?, 1, ?, ?) "
            "ON CONFLICT(bucket_key) DO UPDATE SET "
            "count = CASE WHEN rate_limit_buckets.reset_at <= ? THEN 1 "
            "ELSE rate_limit_buckets.count + 1 END, "
            "window_start = CASE WHEN rate_limit_buckets.reset_at <= ? THEN ? "
            "ELSE rate_limit_buckets.window_start END, "
            "reset_at = CASE WHEN rate_limit_buckets.reset_at <= ? THEN ? "
            "ELSE rate_limit_buckets.reset_at END "
            "WHERE rate_limit_buckets.reset_at <= ? OR rate_limit_buckets.count < ?"
        ).bind(
            f"email-send:{email.lower()}:{ip_hash}",
            now,
            now + 3600,
            now,
            now,
            now,
            now,
            now + 3600,
            now,
            limit_per_hour,
        ).run()
        return changes(result) >= 1

    async def store_code(
        self, *, email: str, code: str, ttl_seconds: int, cooldown_seconds: int
    ) -> bool:
        now = int(time.time())
        result = await self.db.prepare(
            "INSERT INTO email_verification_codes "
            "(email, code_hash, attempt_count, created_at, expires_at, consumed_at) "
            "VALUES (?, ?, 0, ?, ?, NULL) "
            "ON CONFLICT(email) DO UPDATE SET "
            "code_hash = excluded.code_hash, attempt_count = 0, "
            "created_at = excluded.created_at, expires_at = excluded.expires_at, "
            "consumed_at = NULL "
            "WHERE email_verification_codes.consumed_at IS NOT NULL "
            "OR email_verification_codes.expires_at <= ? "
            "OR email_verification_codes.created_at + ? <= ?"
        ).bind(
            email.lower(),
            self.hash_code(code),
            now,
            now + ttl_seconds,
            now,
            cooldown_seconds,
            now,
        ).run()
        return changes(result) == 1

    async def verify_and_consume(self, email: str, code: str, max_attempts: int) -> bool:
        code_hash = self.hash_code(code)
        result = await self.db.prepare(
            "UPDATE email_verification_codes SET "
            "attempt_count = attempt_count + 1, "
            "consumed_at = CASE WHEN code_hash = ? AND attempt_count + 1 <= ? "
            "THEN ? ELSE consumed_at END "
            "WHERE email = ? AND consumed_at IS NULL AND expires_at > ? "
            "AND attempt_count < ?"
        ).bind(
            code_hash,
            max_attempts,
            int(time.time()),
            email.lower(),
            int(time.time()),
            max_attempts,
        ).run()
        if changes(result) != 1:
            return False
        selected = await self.db.prepare(
            "SELECT consumed_at FROM email_verification_codes WHERE email = ?"
        ).bind(email.lower()).first()
        row = to_py(selected)
        return bool(row and row.get("consumed_at") is not None)

    async def latest_created_at(self, email: str) -> int | None:
        result = await self.db.prepare(
            "SELECT created_at FROM email_verification_codes WHERE email = ?"
        ).bind(email.lower()).first()
        row = to_py(result)
        return int(row["created_at"]) if row else None

    async def latest_active_attempt(self, email: str) -> int | None:
        result = await self.db.prepare(
            "SELECT attempt_count FROM email_verification_codes "
            "WHERE email = ? AND consumed_at IS NULL AND expires_at > ?"
        ).bind(email.lower(), int(time.time())).first()
        row = to_py(result)
        return int(row["attempt_count"]) if row else None
