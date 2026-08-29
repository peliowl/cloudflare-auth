import asgi
from workers import WorkerEntrypoint

from app import create_app
from core.context import clear_request_context, set_request_context


app = create_app()


def _text(value) -> str | None:
    if value is None:
        return None
    text = str(value)
    return None if text in {"", "undefined", "null"} else text


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        cf = getattr(request.js_object, "cf", None)
        set_request_context({
            "ip": request.headers.get("cf-connecting-ip"),
            "country": _text(getattr(cf, "country", None)),
            "city": _text(getattr(cf, "city", None)),
            "region": _text(getattr(cf, "region", None)),
            "latitude": _text(getattr(cf, "latitude", None)),
            "longitude": _text(getattr(cf, "longitude", None)),
            "timezone": _text(getattr(cf, "timezone", None)),
            "user_agent": request.headers.get("user-agent"),
        })
        try:
            return await asgi.fetch(app, request, self.env)
        finally:
            clear_request_context()
