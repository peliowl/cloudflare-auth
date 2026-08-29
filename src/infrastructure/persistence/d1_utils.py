"""Helpers for working with D1 results across Workers Python runtime versions.

In newer runtimes, D1's ``.first()`` and row iteration return native Python
dicts directly instead of JS proxies that expose ``.to_py()``.  These helpers
handle both shapes so repository code does not need to care which runtime
version is active.
"""


def to_py(obj):
    """Convert a single D1 row (from ``.first()``) to a plain Python dict.

    Returns *obj* unchanged when it is already a native dict (or any other
    Python object without a ``to_py`` method), and calls ``to_py()`` when the
    object is a Pyodide JS proxy that still requires explicit conversion.
    """
    if obj is None:
        return None
    method = getattr(obj, "to_py", None)
    if callable(method):
        return method()
    return obj


def rows_to_py(result):
    """Convert a D1 ``.run()`` result's ``results`` list to a list of dicts."""
    return [to_py(row) for row in (getattr(result, "results", None) or [])]


def changes(result) -> int:
    """Extract the ``meta.changes`` count from a D1 ``.run()`` / ``.batch()`` result."""
    meta = getattr(result, "meta", None)
    if meta is None:
        return 0
    method = getattr(meta, "to_py", None)
    data = method() if callable(method) else meta
    try:
        return int(data.get("changes", 0))
    except (AttributeError, TypeError, ValueError):
        return 0
