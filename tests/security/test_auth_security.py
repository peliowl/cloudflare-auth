import asyncio
import sys
import types
import time

import pytest

from auth.session_manager import SessionManager
from core.errors import InvalidToken, UnverifiedOAuthEmail, VerificationCodeLocked
from core.jwt_utils import JWTError, JWTUtil
from core.password import PasswordHasher
from core.settings import AppSettings, OAuthProviderConfig
from infrastructure.persistence.verification_repository import VerificationRepository

if "js" not in sys.modules:
    fake_js = types.ModuleType("js")
    fake_js.Headers = object
    fake_js.fetch = object
    sys.modules["js"] = fake_js

from auth.oauth_service import OAuthService


SETTINGS = AppSettings(
    jwt_secret="unit-test-secret-with-at-least-32-chars",
    jwt_issuer="cloudflare-auth",
    jwt_audience="cloudflare-auth-web",
    access_token_ttl_minutes=15,
    refresh_token_ttl_days=7,
    password_iterations=10_000,
    oauth_state_ttl_seconds=300,
    oauth_exchange_ttl_seconds=60,
    email_code_ttl_seconds=300,
    email_code_cooldown_seconds=60,
    email_max_attempts=5,
    resend_api_url="https://resend.test",
    turnstile_siteverify_url="https://turnstile.test",
    cookie_secure=True,
    oauth_providers={},
)


class FakeUserRepo:
    def __init__(self, user):
        self.user = user

    async def get_by_id(self, user_id):
        return self.user if str(user_id) == str(self.user["id"]) else None


class FakeSessionRepo:
    def __init__(self):
        self.rows = {}

    async def create(self, **kwargs):
        session_id = kwargs.get("session_id") or ("session-" + str(len(self.rows) + 1))
        self.rows[session_id] = {"revoked_at": None, **kwargs}
        return session_id

    async def get_active(self, session_id, user_id=None):
        row = self.rows.get(session_id)
        if not row or row["revoked_at"] is not None:
            return None
        if user_id and row["user_id"] != user_id:
            return None
        return row

    async def find(self, session_id, refresh_token_hash):
        return self.rows.get(session_id)

    async def rotate_generation(self, *, previous_session_id, previous_refresh_token_hash, session_id, refresh_token_hash, expires_at):
        previous = self.rows[previous_session_id]
        active = (
            previous["refresh_token_hash"] == previous_refresh_token_hash
            and previous["revoked_at"] is None
        )
        if not active:
            return False
        previous["revoked_at"] = int(time.time())
        await self.create(
            session_id=session_id,
            user_id=previous["user_id"],
            token_family_id=previous["token_family_id"],
            refresh_token_hash=refresh_token_hash,
            expires_at=expires_at,
        )
        return True

    async def revoke_family(self, token_family_id, reason):
        for row in self.rows.values():
            if row["token_family_id"] == token_family_id:
                row["revoked_at"] = int(time.time())

    async def revoke_family_by_session(self, session_id, reason):
        await self.revoke_family(self.rows[session_id]["token_family_id"], reason)


def test_refresh_token_is_rejected_as_access_token():
    token = JWTUtil.create_token(
        {"type": "refresh", "sub": "user"},
        SETTINGS.jwt_secret,
        5,
        issuer=SETTINGS.jwt_issuer,
        audience=SETTINGS.jwt_audience,
    )
    with pytest.raises(JWTError):
        JWTUtil.decode_token(
            token,
            SETTINGS.jwt_secret,
            expected_type="access",
            issuer=SETTINGS.jwt_issuer,
            audience=SETTINGS.jwt_audience,
        )


def test_reused_refresh_token_revokes_whole_family():
    user = {"id": "user-1", "username": "alice", "role": "user"}
    manager = SessionManager(FakeUserRepo(user), FakeSessionRepo(), SETTINGS)
    first = asyncio.run(manager.issue(user))
    second = asyncio.run(manager.rotate(first["refresh_token"]))

    assert second["refresh_token"] != first["refresh_token"]
    with pytest.raises(InvalidToken):
        asyncio.run(manager.rotate(first["refresh_token"]))

    active_rows = [row for row in manager.session_repo.rows.values() if row["revoked_at"] is None]
    assert active_rows == []


class FakeVerificationDB:
    def __init__(self, code):
        self.code_hash = VerificationRepository.hash_code(code)
        self.row = {
            "email": "alice@example.com",
            "code_hash": self.code_hash,
            "attempt_count": 0,
        }

    def prepare(self, sql):
        statement = self
        statement.sql = sql
        return statement

    def bind(self, *params):
        statement = self
        statement.params = params
        return statement

    async def run(self):
        code_hash, max_attempts, _now, email, now, max_attempts_again = self.params
        assert email == self.row["email"]
        assert max_attempts == max_attempts_again == 5
        if self.row["attempt_count"] >= 5:
            return FakeResult(0)

        matched = code_hash == self.row["code_hash"]
        self.row["attempt_count"] += 1
        if matched:
            self.row["consumed_at"] = now
        else:
            self.row["consumed_at"] = None
        return FakeResult(1)

    async def first(self):
        class Row:
            def to_py(self):
                return dict(self.row)

            row = {}

        row.row = self.row
        return row

    async def first(self):
        class Row:
            def to_py(self):
                return dict(self.row)

        row = Row()
        row.row = self.row
        return row


class FakeResult:
    def __init__(self, changes):
        self.meta = {"changes": changes}


def test_verification_code_locks_after_five_failed_attempts():
    service_repo = VerificationRepository(FakeVerificationDB("123456"))
    for _ in range(5):
        assert asyncio.run(service_repo.verify_and_consume("alice@example.com", "000000", 5)) is False
        attempts = asyncio.run(service_repo.latest_active_attempt("alice@example.com"))
    assert attempts == 5
    # Even the correct code is now unacceptable: the atomic attempt guard has closed.
    assert asyncio.run(service_repo.verify_and_consume("alice@example.com", "123456", 5)) is False


def test_password_format_is_versioned_and_upgradeable():
    old_iterations = 10_000
    stored = PasswordHasher.hash_password("password123", old_iterations)
    assert PasswordHasher.verify_password("password123", stored)
    assert PasswordHasher.needs_rehash(stored, 50_000)
    upgraded = PasswordHasher.hash_password("password123", 50_000)
    assert PasswordHasher.needs_rehash(upgraded, 50_000) is False


class FakeGoogleClaims:
    email = "alice@example.com"
    email_verified = False
    verified_email = False
    id = "google-1"
    name = "Alice"
    picture = "https://lh3.googleusercontent.com/a.jpg"


def test_unverified_google_email_cannot_link_or_login():
    config = OAuthProviderConfig(
        name="google",
        authorize_url="https://accounts.google.test/auth",
        token_url="https://oauth.google.test/token",
        userinfo_url="https://userinfo.google.test",
        scope="openid email profile",
        client_id_var="GOOGLE_CLIENT_ID",
        client_secret_var="GOOGLE_CLIENT_SECRET",
    )
    probe = OAuthService.__new__(OAuthService)
    class FakeHeaders:
        @staticmethod
        def new():
            return type("H", (), {"set": lambda *args: None})()

    class FakeFetchModule:
        Headers = FakeHeaders
        @staticmethod
        async def fetch(*args, **kwargs):
            class Response:
                ok = True
                @staticmethod
                async def json():
                    return FakeGoogleClaims()

            return Response()

    sys.modules["js"] = FakeFetchModule()
    with pytest.raises(UnverifiedOAuthEmail):
        asyncio.run(probe._get_user_info("google", config, "provider-token"))
