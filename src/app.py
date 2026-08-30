from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from fastapi.responses import RedirectResponse
from starlette.datastructures import Headers
from starlette.requests import Request
from urllib.parse import urlparse

from auth.oauth_router import oauth_router
from auth.dependencies import get_current_user_or_none
from auth.router import auth_router
from core.errors import DomainError
from users.router import users_router


def create_app() -> FastAPI:
    app = FastAPI(title="cloudflare-auth", docs_url=None, redoc_url=None)
    app.include_router(auth_router)
    app.include_router(oauth_router)
    app.include_router(users_router)

    @app.get("/", include_in_schema=False)
    @app.get("/index", include_in_schema=False)
    @app.get("/index.html", include_in_schema=False)
    async def _redirect_index(
        current_user: dict | None = Depends(get_current_user_or_none),
    ):
        target = "/profile.html" if current_user else "/login.html"
        return RedirectResponse(
            url=target,
            status_code=302,
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/healthz", include_in_schema=False)
    async def healthz():
        return {"status": "ok"}

    @app.exception_handler(DomainError)
    async def domain_error_handler(request: Request, exc: DomainError):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": [],
                }
            },
        )

    class SecurityMiddleware:
        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope["type"] != "http":
                await self.app(scope, receive, send)
                return

            method = scope.get("method", "GET").upper()
            origin = Headers(scope=scope).get("origin")
            if method in {"POST", "PUT", "PATCH", "DELETE"} and origin:
                origin_host = urlparse(origin).hostname
                target_host = urlparse(str(Request(scope).url)).hostname
                if origin_host != target_host:
                    response = JSONResponse(
                        status_code=403,
                        content={
                            "error": {
                                "code": "origin_denied",
                                "message": "请求来源无效",
                            }
                        },
                    )
                    await response(scope, receive, send)
                    return

            async def send_with_security_headers(message):
                if message["type"] == "http.response.start":
                    headers = message.setdefault("headers", [])
                    values = {
                        b"x-content-type-options": b"nosniff",
                        b"referrer-policy": b"strict-origin-when-cross-origin",
                    }
                    existing = {key.lower() for key, _ in headers}
                    for key, value in values.items():
                        if key not in existing:
                            headers.append((key, value))
                await send(message)

            await self.app(scope, receive, send_with_security_headers)

    app.add_middleware(SecurityMiddleware)

    return app
