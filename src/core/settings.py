from dataclasses import dataclass
import os


@dataclass(frozen=True)
class OAuthProviderConfig:
    name: str
    authorize_url: str
    token_url: str
    userinfo_url: str
    scope: str
    client_id_var: str
    client_secret_var: str
    userinfo_emails_url: str | None = None
    email_verified_required: bool = True


@dataclass(frozen=True)
class AppSettings:
    jwt_secret: str
    jwt_issuer: str
    jwt_audience: str
    access_token_ttl_minutes: int
    refresh_token_ttl_days: int
    password_iterations: int
    oauth_state_ttl_seconds: int
    oauth_exchange_ttl_seconds: int
    email_code_ttl_seconds: int
    email_code_cooldown_seconds: int
    email_max_attempts: int
    resend_api_url: str
    turnstile_siteverify_url: str
    cookie_secure: bool
    oauth_providers: dict[str, OAuthProviderConfig]

    @property
    def refresh_token_ttl_minutes(self) -> int:
        return self.refresh_token_ttl_days * 24 * 60

    @classmethod
    def from_env(cls, env) -> "AppSettings":
        secret = _required(env, "JWT_SECRET")
        if len(secret) < 32:
            raise RuntimeError("JWT_SECRET must be at least 32 characters")

        redirect_base = _optional(env, "OAUTH_REDIRECT_BASE_URL", "")
        google_client_id_var = "GOOGLE_CLIENT_ID"
        github_client_id_var = "GITHUB_CLIENT_ID"
        providers = {
            "google": OAuthProviderConfig(
                name="google",
                authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
                token_url="https://oauth2.googleapis.com/token",
                userinfo_url="https://www.googleapis.com/oauth2/v2/userinfo",
                userinfo_emails_url=None,
                scope="openid email profile",
                client_id_var=google_client_id_var,
                client_secret_var="GOOGLE_CLIENT_SECRET",
            ),
            "github": OAuthProviderConfig(
                name="github",
                authorize_url="https://github.com/login/oauth/authorize",
                token_url="https://github.com/login/oauth/access_token",
                userinfo_url="https://api.github.com/user",
                userinfo_emails_url="https://api.github.com/user/emails",
                scope="read:user user:email",
                client_id_var=github_client_id_var,
                client_secret_var="GITHUB_CLIENT_SECRET",
            ),
        }
        _required(env, google_client_id_var)
        _required(env, "GOOGLE_CLIENT_SECRET")
        _required(env, github_client_id_var)
        _required(env, "GITHUB_CLIENT_SECRET")
        if not redirect_base:
            raise RuntimeError("OAUTH_REDIRECT_BASE_URL is required")

        return cls(
            jwt_secret=str(secret),
            jwt_issuer=_optional(env, "JWT_ISSUER", "cloudflare-auth"),
            jwt_audience=_optional(env, "JWT_AUDIENCE", "cloudflare-auth-web"),
            access_token_ttl_minutes=_int(
                env, "ACCESS_TOKEN_TTL_MINUTES", 15, minimum=1, maximum=60
            ),
            refresh_token_ttl_days=_int(
                env, "REFRESH_TOKEN_TTL_DAYS", 7, minimum=1, maximum=30
            ),
            password_iterations=_int(
                env, "PASSWORD_PBKDF2_ITERATIONS", 100_000, minimum=10_000, maximum=1_000_000
            ),
            oauth_state_ttl_seconds=_int(
                env, "OAUTH_STATE_TTL", 300, minimum=60, maximum=3600
            ),
            oauth_exchange_ttl_seconds=_int(
                env, "OAUTH_EXCHANGE_CODE_TTL", 60, minimum=30, maximum=600
            ),
            email_code_ttl_seconds=_int(
                env, "EMAIL_CODE_TTL", 300, minimum=60, maximum=3600
            ),
            email_code_cooldown_seconds=_int(
                env, "EMAIL_CODE_COOLDOWN", 60, minimum=30, maximum=600
            ),
            email_max_attempts=_int(
                env, "EMAIL_CODE_MAX_ATTEMPTS", 5, minimum=3, maximum=10
            ),
            resend_api_url="https://api.resend.com/emails",
            turnstile_siteverify_url=(
                "https://challenges.cloudflare.com/turnstile/v0/siteverify"
            ),
            cookie_secure=redirect_base.startswith("https://"),
            oauth_providers=providers,
        )


def _required(env, key: str) -> str:
    value = _optional(env, key, "")
    if not value or value in {"undefined", "null"}:
        raise RuntimeError(f"{key} is required")
    return value


def _optional(env, key: str, default: str) -> str:
    value = getattr(env, key, os.environ.get(key))
    if value is None:
        return default
    text = str(value)
    return "" if text in {"undefined", "null"} else text


def _int(env, key: str, default: int, *, minimum: int, maximum: int) -> int:
    try:
        value = int(_optional(env, key, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))
