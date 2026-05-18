from fastapi import Request
from slowapi import Limiter


def _device_key(request: Request) -> str:
    """Key function for SlowAPI — uses X-Device-Id header.

    The HTTP middleware in main.py guarantees this header is present and
    ≤64 chars before any /ai/* request reaches SlowAPI, so the fallback
    here is only hit for non-AI routes (e.g. /health).
    """
    device_id = request.headers.get("X-Device-Id", "").strip()
    return device_id or f"ip:{request.client.host}"


limiter = Limiter(key_func=_device_key)
