from contextvars import ContextVar


_request_context = ContextVar("request_context", default=None)


def set_request_context(context: dict) -> None:
    _request_context.set(context)


def clear_request_context() -> None:
    _request_context.set(None)


def current_request_context() -> dict | None:
    return _request_context.get()


def read_request_info() -> dict:
    context = current_request_context() or {}
    keys = ("ip", "country", "city", "region", "latitude", "longitude", "timezone", "user_agent")
    return {key: context.get(key) for key in keys}
