import asyncio
from pathlib import Path
import sys
import types
from urllib.parse import parse_qsl

from auth.oauth_service import OAuthService
from core.settings import AppSettings


class FakeHeaders:
    @classmethod
    def new(cls):
        return cls()

    def __init__(self):
        self.values = {}

    def set(self, name, value):
        self.values[name] = value


class FakeStateRepository:
    async def create(self, **kwargs):
        return "state-id"


class FakeUserRepository:
    def __init__(self, *, existing_oauth=None, existing_email=None, existing_username=None):
        self.existing_oauth = existing_oauth
        self.existing_email = existing_email
        self.existing_username = existing_username
        self.created_oauth = None
        self.created_user = None

    async def get_oauth_account(self, provider, provider_user_id):
        return self.existing_oauth

    async def get_by_email(self, email):
        return self.existing_email

    async def get_by_username(self, username):
        return self.existing_username

    async def create_user_with_oauth(self, **kwargs):
        self.created_user = kwargs
        return {"id": "new-user-id", "username": kwargs["username"], "email": kwargs["email"], "role": "user"}

    async def create_oauth_account(self, *args, **kwargs):
        self.created_oauth = {"args": args, "kwargs": kwargs}


def _settings():
    env = types.SimpleNamespace(
        JWT_SECRET="test-jwt-secret-that-is-at-least-32-chars",
        GOOGLE_CLIENT_ID="google-id",
        GOOGLE_CLIENT_SECRET="google-secret",
        GITHUB_CLIENT_ID="github-id",
        GITHUB_CLIENT_SECRET="github-secret",
        OAUTH_REDIRECT_BASE_URL="http://127.0.0.1:8787",
    )
    return AppSettings.from_env(env)


def test_github_provider_is_registered():
    settings = _settings()
    config = settings.oauth_providers["github"]

    assert config.authorize_url == "https://github.com/login/oauth/authorize"
    assert config.token_url == "https://github.com/login/oauth/access_token"
    assert config.userinfo_url == "https://api.github.com/user"
    assert config.userinfo_emails_url == "https://api.github.com/user/emails"
    assert config.scope == "read:user user:email"


def test_github_authorization_url_uses_minimum_scope_and_state():
    settings = _settings()
    env = types.SimpleNamespace(
        GITHUB_CLIENT_ID="github-id",
        GITHUB_CLIENT_SECRET="github-secret",
    )
    service = OAuthService(env, None, FakeStateRepository(), None, settings)

    url = asyncio.run(service.get_authorization_url("github", "http://127.0.0.1:8787/auth/oauth/callback/github"))
    params = dict(parse_qsl(url.split("?", 1)[1]))

    assert params["client_id"] == "github-id"
    assert params["redirect_uri"] == "http://127.0.0.1:8787/auth/oauth/callback/github"
    assert params["response_type"] == "code"
    assert params["scope"] == "read:user user:email"
    assert params["state"] == "state-id"
    assert "prompt" not in params


def test_github_user_info_maps_stable_id_username_and_primary_email(monkeypatch):
    monkeypatch.setitem(sys.modules, "js", types.SimpleNamespace(Headers=FakeHeaders))
    settings = _settings()
    service = OAuthService({}, None, None, None, settings)
    calls = []
    headers_seen = []

    async def fake_request_json(url, *, method, headers, body=None):
        calls.append(url)
        headers_seen.append(headers.values)
        if url == "https://api.github.com/user":
            return types.SimpleNamespace(
                id=123456,
                login="octocat",
                name=None,
                avatar_url="https://avatars.githubusercontent.com/u/1?v=4",
            )
        return [
            types.SimpleNamespace(email="secondary@example.test", primary=False, verified=True),
            types.SimpleNamespace(email="Octocat@example.test", primary=True, verified=True),
        ]

    monkeypatch.setattr(service, "_request_json", fake_request_json)
    info = asyncio.run(
        service._get_user_info("github", settings.oauth_providers["github"], "github-token")
    )

    assert calls == ["https://api.github.com/user", "https://api.github.com/user/emails"]
    assert headers_seen[0]["Authorization"] == "Bearer github-token"
    assert headers_seen[0]["Accept"] == "application/vnd.github+json"
    assert headers_seen[0]["User-Agent"] == "cloudflare-auth"
    assert headers_seen[0]["X-GitHub-Api-Version"] == "2026-03-10"
    assert info == {
        "email": "octocat@example.test",
        "email_verified": True,
        "name": "octocat",
        "provider_username": "octocat",
        "provider_user_id": "123456",
        "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
    }


def test_github_avatar_domain_whitelist():
    assert OAuthService._https_avatar("https://avatars.githubusercontent.com/u/1?v=4")
    assert OAuthService._https_avatar("https://lh3.google.com/a/user") == "https://lh3.google.com/a/user"
    assert not OAuthService._https_avatar("https://evil.example/avatar.png")


def test_github_identity_registers_new_user():
    settings = _settings()
    repo = FakeUserRepository()
    service = OAuthService({}, repo, None, None, settings)

    user = asyncio.run(service._find_or_create_user(
        provider="github",
        provider_user_id="123456",
        email="octocat@example.test",
        name="Octocat",
        provider_username="octocat",
        avatar_url="https://avatars.githubusercontent.com/u/1?v=4",
        access_token_expires_at=None,
    ))

    assert user["id"] == "new-user-id"
    assert repo.created_user == {
        "username": "Octocat",
        "email": "octocat@example.test",
        "provider": "github",
        "provider_user_id": "123456",
        "provider_email": "octocat@example.test",
        "provider_username": "octocat",
        "provider_name": "Octocat",
        "provider_avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
        "access_token_expires_at": None,
    }


def test_github_identity_binds_existing_verified_email_user():
    settings = _settings()
    repo = FakeUserRepository(existing_email={"id": "existing-user-id"})
    service = OAuthService({}, repo, None, None, settings)

    user = asyncio.run(service._find_or_create_user(
        provider="github",
        provider_user_id="123456",
        email="existing@example.test",
        name="Octocat",
        provider_username="octocat",
        avatar_url="https://avatars.githubusercontent.com/u/1?v=4",
        access_token_expires_at=None,
    ))

    assert user["id"] == "existing-user-id"
    assert repo.created_oauth == {
        "args": ("existing-user-id", "github", "123456"),
        "kwargs": {
            "provider_email": "existing@example.test",
            "provider_username": "octocat",
            "provider_name": "Octocat",
            "provider_avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
            "access_token_expires_at": None,
        },
    }


def test_register_page_links_to_github_oauth():
    html = (Path(__file__).parents[1] / "public" / "register.html").read_text(encoding="utf-8")

    assert 'href="/auth/oauth/github"' in html
