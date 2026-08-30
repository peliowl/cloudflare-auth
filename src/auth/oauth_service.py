import base64
import os
import time
from urllib.parse import urlencode

from auth.session_manager import SessionManager
from core.errors import OAuthProviderError, OAuthStateInvalid, UnverifiedOAuthEmail
from core.settings import AppSettings, OAuthProviderConfig
from infrastructure.persistence.security_state_repository import SecurityStateRepository
from users.repository import UserRepository


class OAuthService:
    def __init__(
        self,
        env,
        user_repo: UserRepository,
        state_repo: SecurityStateRepository,
        session_manager: SessionManager,
        settings: AppSettings,
    ):
        self.env = env
        self.user_repo = user_repo
        self.state_repo = state_repo
        self.session_manager = session_manager
        self.settings = settings

    async def get_authorization_url(self, provider: str, redirect_uri: str) -> str:
        config = self._config(provider)
        state_id = await self.state_repo.create(
            purpose=SecurityStateRepository.PURPOSE_OAUTH_STATE,
            provider=provider,
            payload={"redirect_uri": redirect_uri},
            ttl_seconds=self.settings.oauth_state_ttl_seconds,
        )
        params = {
            "client_id": self._client_id(config),
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": config.scope,
            "state": state_id,
        }
        if provider != "github":
            params["prompt"] = "select_account"
        return f"{config.authorize_url}?{urlencode(params)}"

    async def handle_callback(
        self,
        provider: str,
        code: str,
        state: str,
        redirect_uri: str,
        *,
        user_agent: str | None = None,
        ip: str | None = None,
    ) -> dict:
        config = self._config(provider)
        state_data = await self.state_repo.consume(
            purpose=SecurityStateRepository.PURPOSE_OAUTH_STATE,
            state_id=state,
            provider=provider,
        )
        if not state_data:
            raise OAuthStateInvalid()

        token_data = await self._exchange_code(config, code, redirect_uri)
        user_info = await self._get_user_info(provider, config, token_data["access_token"])
        if not user_info["email_verified"]:
            raise UnverifiedOAuthEmail()

        expires_at = None
        if token_data.get("expires_in"):
            expires_at = time.strftime(
                "%Y-%m-%dT%H:%M:%SZ",
                time.gmtime(int(time.time()) + int(token_data["expires_in"])),
            )

        user = await self._find_or_create_user(
            provider=provider,
            provider_user_id=user_info["provider_user_id"],
            email=user_info["email"],
            name=user_info["name"],
            provider_username=user_info.get("provider_username"),
            avatar_url=user_info.get("avatar_url"),
            access_token_expires_at=expires_at,
        )
        tokens = await self.session_manager.issue(
            user,
            user_agent=user_agent,
            ip=ip,
        )
        return {**tokens, "user_id": str(user["id"])}

    async def _exchange_code(self, config: OAuthProviderConfig, code: str, redirect_uri: str) -> dict:
        from js import Headers

        headers = Headers.new()
        headers.set("Content-Type", "application/x-www-form-urlencoded")
        headers.set("Accept", "application/json")
        body = urlencode({
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": self._client_id(config),
            "client_secret": self._client_secret(config),
        })
        data = await self._request_json(config.token_url, method="POST", headers=headers, body=body)
        access_token = self._attr(data, "access_token")
        if not access_token:
            raise OAuthProviderError()
        expires_in = self._attr(data, "expires_in")
        try:
            expires_value = int(expires_in) if expires_in else None
        except (TypeError, ValueError):
            expires_value = None
        return {"access_token": access_token, "expires_in": expires_value}

    async def _get_user_info(self, provider: str, config: OAuthProviderConfig, access_token: str) -> dict:
        from js import Headers

        headers = Headers.new()
        headers.set("Authorization", f"Bearer {access_token}")
        headers.set("Accept", "application/json")
        if provider == "github":
            headers.set("Accept", "application/vnd.github+json")
            headers.set("User-Agent", "cloudflare-auth")
            headers.set("X-GitHub-Api-Version", "2026-03-10")

            user = await self._request_json(config.userinfo_url, method="GET", headers=headers)
            provider_user_id = self._attr(user, "id")
            provider_username = self._attr(user, "login")
            if not provider_user_id or not provider_username:
                raise OAuthProviderError("第三方账号缺少必需信息")

            display_name = self._attr(user, "name") or provider_username
            avatar_url = self._https_avatar(self._attr(user, "avatar_url"))

            emails = await self._request_json(
                config.userinfo_emails_url, method="GET", headers=headers
            ) if config.userinfo_emails_url else []
            email = None
            email_verified = False
            for item in emails:
                if self._bool(item, "primary") and self._bool(item, "verified"):
                    email = self._attr(item, "email")
                    email_verified = True
                    break
        else:
            data = await self._request_json(config.userinfo_url, method="GET", headers=headers)
            email = self._attr(data, "email")
            provider_user_id = self._attr(data, "id") or self._attr(data, "sub")
            if not email or not provider_user_id:
                raise OAuthProviderError("第三方账号缺少必需信息")

            verified_raw = self._attr(data, "email_verified") or self._attr(data, "verified_email")
            email_verified = str(verified_raw).lower() in {"1", "true", "yes"}
            display_name = self._attr(data, "name") or email.split("@")[0]
            avatar_url = self._https_avatar(self._attr(data, "picture"))
            provider_username = None

        if config.email_verified_required and not email_verified:
            raise UnverifiedOAuthEmail()
        if not email:
            raise OAuthProviderError("第三方账号缺少必需信息")
        return {
            "email": email.lower(),
            "email_verified": email_verified,
            "name": display_name,
            "provider_username": provider_username,
            "provider_user_id": provider_user_id,
            "avatar_url": avatar_url,
        }

    async def _find_or_create_user(
        self,
        *,
        provider: str,
        provider_user_id: str,
        email: str,
        name: str,
        provider_username: str | None,
        avatar_url: str | None,
        access_token_expires_at: str | None,
    ) -> dict:
        existing_oauth = await self.user_repo.get_oauth_account(provider, provider_user_id)
        if existing_oauth:
            await self.user_repo.update_oauth_account(
                provider,
                provider_user_id,
                provider_email=email,
                provider_username=provider_username,
                provider_name=name,
                provider_avatar_url=avatar_url,
                access_token_expires_at=access_token_expires_at,
            )
            return existing_oauth

        existing_user = await self.user_repo.get_by_email(email)
        if existing_user:
            # The caller has already rejected unverified provider emails.
            await self.user_repo.create_oauth_account(
                existing_user["id"], provider, provider_user_id,
                provider_email=email,
                provider_username=provider_username,
                provider_name=name,
                provider_avatar_url=avatar_url,
                access_token_expires_at=access_token_expires_at,
            )
            return existing_user

        username = name
        if await self.user_repo.get_by_username(username):
            suffix = base64.urlsafe_b64encode(os.urandom(6)).rstrip(b"=").decode("ascii")
            username = f"{name}_{suffix}"
        return await self.user_repo.create_user_with_oauth(
            username=username,
            email=email,
            provider=provider,
            provider_user_id=provider_user_id,
            provider_email=email,
            provider_username=provider_username,
            provider_name=name,
            provider_avatar_url=avatar_url,
            access_token_expires_at=access_token_expires_at,
        )

    async def _request_json(self, url: str, *, method: str, headers, body: str | None = None):
        from js import fetch

        try:
            response = await fetch(url, method=method, headers=headers, body=body)
            if not response.ok:
                raise OAuthProviderError()
            return await response.json()
        except OAuthProviderError:
            raise
        except Exception as exc:
            raise OAuthProviderError() from exc

    @staticmethod
    def _bool(obj, key: str) -> bool:
        try:
            return bool(getattr(obj, key, None))
        except Exception:
            return False

    @staticmethod
    def _attr(obj, key: str) -> str | None:
        try:
            value = getattr(obj, key, None)
            if value is None:
                return None
            text = str(value)
            return None if text in {"undefined", "null", ""} else text
        except Exception:
            return None

    @staticmethod
    def _https_avatar(url: str | None) -> str | None:
        if not url or not url.startswith("https://"):
            return None
        from urllib.parse import urlparse

        host = urlparse(url).hostname or ""
        allowed_hosts = {"avatars.githubusercontent.com", "lh3.google.com"}
        allowed_suffixes = (".googleusercontent.com",)
        return url if host in allowed_hosts or host.endswith(allowed_suffixes) else None

    def _config(self, provider: str) -> OAuthProviderConfig:
        try:
            return self.settings.oauth_providers[provider]
        except KeyError as exc:
            raise OAuthProviderError("不支持的登录方式") from exc

    def _client_id(self, config: OAuthProviderConfig) -> str:
        from core.settings import _optional

        return _optional(self.env, config.client_id_var, "")

    def _client_secret(self, config: OAuthProviderConfig) -> str:
        from core.settings import _optional

        return _optional(self.env, config.client_secret_var, "")
