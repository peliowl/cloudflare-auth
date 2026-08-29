import sys
import os

# Add src to path so imports work
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

# The Cloudflare Python Worker supplies the tiny ``asgi`` bridge at runtime. Tests
# only need its environment dependency marker to import the FastAPI application.
if "asgi" not in sys.modules:
    try:
        import asgi  # noqa: F401
    except ImportError:
        import types

        asgi_stub = types.ModuleType("asgi")
        asgi_stub.env = object()
        sys.modules["asgi"] = asgi_stub
