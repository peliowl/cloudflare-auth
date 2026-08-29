import hashlib
import json
import secrets

from core.errors import (
    EmailAlreadyRegistered,
    ExternalServiceError,
    RateLimited,
    VerificationCodeInvalid,
    VerificationCodeLocked,
)
from core.settings import AppSettings
from infrastructure.persistence.verification_repository import VerificationRepository
from users.repository import UserRepository


class EmailVerificationService:
    def __init__(self, env, settings: AppSettings):
        self.env = env
        self.settings = settings
        self.repo = VerificationRepository(env.DB)

    def _generate_code(self) -> str:
        return "".join(secrets.choice("0123456789") for _ in range(6))

    async def verify_turnstile(self, token: str, remote_ip: str | None) -> bool:
        from js import Headers, fetch

        headers = Headers.new()
        headers.set("Content-Type", "application/json")
        body = {"secret": str(self.env.TURNSTILE_SECRET_KEY), "response": token}
        if remote_ip:
            body["remoteip"] = remote_ip

        try:
            response = await fetch(
                self.settings.turnstile_siteverify_url,
                method="POST",
                headers=headers,
                body=json.dumps(body),
            )
            if not response.ok:
                raise ExternalServiceError("人机验证服务暂时不可用，请稍后重试")
            data = await response.json()
        except ExternalServiceError:
            raise
        except Exception as exc:
            raise ExternalServiceError("人机验证服务暂时不可用，请稍后重试") from exc

        try:
            return bool(data.success) and str(data.success).lower() != "false"
        except Exception:
            return False

    async def send_verification_code(
        self, email: str, turnstile_token: str, remote_ip: str | None
    ) -> None:
        valid = await self.verify_turnstile(turnstile_token, remote_ip)
        if not valid:
            raise RateLimited("人机验证失败，请重试")

        if await UserRepository(self.env.DB).get_by_email(email):
            raise EmailAlreadyRegistered()

        ip_hash = hashlib.sha256((remote_ip or "").encode()).hexdigest()
        if not await self.repo.consume_send_slot(email=email, ip_hash=ip_hash):
            raise RateLimited()

        code = self._generate_code()
        stored = await self.repo.store_code(
            email=email,
            code=code,
            ttl_seconds=self.settings.email_code_ttl_seconds,
            cooldown_seconds=self.settings.email_code_cooldown_seconds,
        )
        if not stored:
            raise RateLimited("验证码已发送，请稍后再试")

        try:
            template_id = self._get_template_id()
            if template_id:
                await self._send_email_with_template(email, template_id, code)
            else:
                await self._send_email(email, "您的验证码", self._build_email_html(code))
        except Exception:
            # Do not let a provider outage leave an unusable code blocking retries.
            await self.repo.delete_code(email)
            raise

    async def verify_and_consume(self, email: str, code: str) -> bool:
        matched = await self.repo.verify_and_consume(
            email, code, self.settings.email_max_attempts
        )
        if matched:
            return True
        attempts = await self.repo.latest_active_attempt(email)
        if attempts is not None and int(attempts) >= self.settings.email_max_attempts:
            raise VerificationCodeLocked()
        raise VerificationCodeInvalid()

    async def delete_code(self, email: str) -> None:
        await self.repo.delete_code(email)

    def _build_email_html(self, code: str) -> str:
        minutes = max(self.settings.email_code_ttl_seconds // 60, 1)
        return f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"></head>
<body style="margin:0;background:#fafafa;font-family:sans-serif;">
  <div style="padding:40px;text-align:center;">
    <p>您的邮箱验证码</p>
    <div style="font-size:36px;font-weight:700;letter-spacing:8px;">{code}</div>
    <p>验证码有效期为 {minutes} 分钟</p>
  </div>
</body></html>"""

    def _get_template_id(self) -> str | None:
        try:
            value = getattr(self.env, "RESEND_TEMPLATE_ID", None)
            text = "" if value is None else str(value)
            return None if text in {"", "undefined", "null"} else text
        except Exception:
            return None

    async def _send_email_with_template(self, to_email: str, template_id: str, code: str) -> None:
        from js import Headers, fetch

        headers = Headers.new()
        headers.set("Authorization", f"Bearer {self.env.RESEND_API_KEY}")
        headers.set("Content-Type", "application/json")
        body = json.dumps({
            "from": str(self.env.RESEND_FROM_EMAIL),
            "to": [to_email],
            "subject": "您的验证码",
            "template": {
                "id": template_id,
                "variables": {"verification_code": code},
            },
        })
        await self._post_resend(fetch, headers, body)

    async def _send_email(self, to_email: str, subject: str, html: str) -> None:
        from js import Headers, fetch

        headers = Headers.new()
        headers.set("Authorization", f"Bearer {self.env.RESEND_API_KEY}")
        headers.set("Content-Type", "application/json")
        body = json.dumps({
            "from": str(self.env.RESEND_FROM_EMAIL),
            "to": [to_email],
            "subject": subject,
            "html": html,
        })
        await self._post_resend(fetch, headers, body)

    async def _post_resend(self, fetch, headers, body: str) -> None:
        try:
            response = await fetch(
                self.settings.resend_api_url,
                method="POST",
                headers=headers,
                body=body,
            )
            if not response.ok:
                raise ExternalServiceError("邮件发送失败，请稍后重试")
        except ExternalServiceError:
            raise
        except Exception as exc:
            raise ExternalServiceError("邮件发送失败，请稍后重试") from exc
