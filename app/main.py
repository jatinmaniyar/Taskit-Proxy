import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from app.middleware.rate_limit import limiter
from app.routers import ai

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not os.getenv("GEMINI_API_KEY", "").strip():
        logger.warning("GEMINI_API_KEY is not set — all /ai/* endpoints will return 503")
    yield


app = FastAPI(
    title="Task It AI Proxy",
    description="Lightweight AI proxy for the Task It Android app. Forwards requests to Gemini and returns structured JSON.",
    version="1.0.0",
    lifespan=lifespan,
)

# Attach the limiter so SlowAPI can find it via app.state.limiter
app.state.limiter = limiter


# ---------------------------------------------------------------------------
# Middleware — validate X-Device-Id on every /ai/* request
# ---------------------------------------------------------------------------

@app.middleware("http")
async def require_device_id(request: Request, call_next):
    if request.url.path.startswith("/ai/"):
        device_id = request.headers.get("X-Device-Id", "").strip()
        if not device_id:
            return JSONResponse(
                status_code=400,
                content={"error": "missing_device_id", "detail": "X-Device-Id header is required"},
            )
        if len(device_id) > 64:
            return JSONResponse(
                status_code=400,
                content={"error": "invalid_device_id", "detail": "X-Device-Id must be 64 characters or fewer"},
            )
    return await call_next(request)


# ---------------------------------------------------------------------------
# Exception handlers
# ---------------------------------------------------------------------------

@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    # Derive a sensible retry_after from the limit string (e.g. "30 per 1 hour")
    limit_str = ""
    try:
        limit_str = str(exc.limit.limit).lower()
    except Exception:
        pass

    if "day" in limit_str:
        retry_after = 86400
    elif "hour" in limit_str:
        retry_after = 3600
    elif "minute" in limit_str:
        retry_after = 60
    else:
        retry_after = 3600

    return JSONResponse(
        status_code=429,
        content={"error": "rate_limited", "retry_after": retry_after},
        headers={"Retry-After": str(retry_after)},
    )


# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

app.include_router(ai.router)


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------

@app.get("/health", tags=["meta"])
async def health():
    return {"status": "ok"}
