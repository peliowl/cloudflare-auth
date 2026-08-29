from core.errors import (
    EmailAlreadyRegistered,
    InvalidCredentials,
    UsernameAlreadyTaken,
)
from core.jwt_utils import JWTUtil, JWTError, JWTExpiredError
from core.password import PasswordHasher
from core.settings import AppSettings
from users.repository import UserRepository
from auth.session_manager import SessionManager


class AuthService:
    def __init__(
        self,
        user_repo: UserRepository,
        session_manager: SessionManager,
        settings: AppSettings,
    ):
        self.user_repo = user_repo
        self.session_manager = session_manager
        self.settings = settings

    async def register(self, username: str, email: str, password: str) -> dict:
        """Register a new user. Returns user info dict."""
        existing = await self.user_repo.get_by_email(email)
        if existing:
            raise EmailAlreadyRegistered()

        existing = await self.user_repo.get_by_username(username)
        if existing:
            raise UsernameAlreadyTaken()

        password_hash = PasswordHasher.hash_password(password, self.settings.password_iterations)
        user = await self.user_repo.create_user(username, email, password_hash)
        # Re-query to get DB-generated created_at
        full_user = await self.user_repo.get_by_id(user["id"])
        return {
            "id": full_user["id"],
            "username": full_user["username"],
            "email": full_user["email"],
            "role": full_user["role"],
            "created_at": full_user["created_at"],
        }

    async def login(self, email: str, password: str, request_info: dict | None = None) -> dict:
        """Authenticate user and return tokens."""
        user = await self.user_repo.get_by_email(email)
        if not user or not user.get("password_hash"):
            raise InvalidCredentials()

        if not PasswordHasher.verify_password(password, user["password_hash"]):
            raise InvalidCredentials()

        if PasswordHasher.needs_rehash(user["password_hash"], self.settings.password_iterations):
            rehashed = PasswordHasher.hash_password(password, self.settings.password_iterations)
            await self.user_repo.update_password(user["id"], rehashed)

        info = request_info or {}
        return await self.session_manager.issue(
            user,
            user_agent=info.get("user_agent"),
            ip=info.get("ip"),
        )
