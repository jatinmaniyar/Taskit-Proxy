# Task It — AI Proxy

Lightweight FastAPI backend that accepts requests from the Task It Android app,
forwards them to **Gemini 1.5 Flash**, validates the response, and returns
structured JSON. The Gemini API key lives only here — never in the APK.

---

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/ai/tiko-suggestion` | Suggest urgency/consequence/impact/effort/dependency values for a task |
| POST | `/ai/reward-cost` | Estimate Tiko cost and category for a reward |
| POST | `/ai/breakdown` | Break a goal into 2–8 actionable subtasks |
| POST | `/ai/schedule-suggest` | Suggest optimal time slots for a list of tasks |
| POST | `/ai/insights` | Generate a weekly productivity digest |
| POST | `/ai/task-description` | Write a description and suggest tags for a task |
| GET  | `/health` | Health check |

All `/ai/*` endpoints require the header `X-Device-Id: <device-uuid>`.

### Rate limits (per device)
- 30 requests / hour
- 100 requests / day

---

## Local development

### 1. Clone and install

```bash
git clone <your-repo-url>
cd taskit-proxy
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows
.venv\Scripts\activate

pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env and set your real Gemini API key
```

Get a free Gemini API key at <https://aistudio.google.com/app/apikey>.

### 3. Run

```bash
uvicorn app.main:app --reload
```

Server starts at `http://localhost:8000`.
Interactive docs: `http://localhost:8000/docs`.

---

## Deploy to Railway

### Prerequisites
- A [Railway](https://railway.app) account (free tier is sufficient to start)
- A Gemini API key

### Step-by-step

#### 1. Push your code to GitHub

```bash
git init
git add .
git commit -m "Initial commit"
gh repo create taskit-proxy --public --push
# or push to an existing repo
```

#### 2. Create a new Railway project

1. Go to [railway.app/new](https://railway.app/new)
2. Click **Deploy from GitHub repo**
3. Select the `taskit-proxy` repository
4. Railway detects the `Procfile` automatically — no extra config needed

#### 3. Set the environment variable

In the Railway project dashboard:

1. Click your service → **Variables** tab
2. Click **New Variable**
3. Set `GEMINI_API_KEY` = `<your key>`
4. Click **Add**

Railway redeploys automatically.

#### 4. Get your URL

1. Click **Settings** → **Domains**
2. Click **Generate Domain** (e.g. `taskit-proxy-production.up.railway.app`)

Use this URL as the base URL in your Android app:

```
https://taskit-proxy-production.up.railway.app
```

#### 5. Verify deployment

```bash
curl https://taskit-proxy-production.up.railway.app/health
# → {"status":"ok"}

curl -X POST https://taskit-proxy-production.up.railway.app/ai/task-description \
  -H "Content-Type: application/json" \
  -H "X-Device-Id: test-device-001" \
  -d '{"title": "Buy groceries"}'
```

---

## Architecture notes

### Rate limiting
Rate limits are tracked in-memory per process. For a single-instance Railway
deployment this is fine. If you ever scale to multiple instances, swap
`slowapi`'s default `MemoryStorage` for a Redis-backed store:

```python
# app/middleware/rate_limit.py
from slowapi import Limiter
from slowapi.util import get_remote_address
from limits.storage import RedisStorage

limiter = Limiter(
    key_func=_device_key,
    storage_uri="redis://your-redis-host:6379",
)
```

Add a Railway Redis plugin and set `REDIS_URL` in your environment.

### Gemini errors
All Gemini failures (timeout, quota exceeded, invalid JSON, safety blocks)
return `503 {"error": "ai_unavailable"}` so the Android app can show a
consistent error state without leaking internal details.

### Adding a secret key (optional hardening)
If you want to prevent unauthorized clients from hitting the proxy, add a
shared secret header check in `app/main.py`:

```python
@app.middleware("http")
async def check_api_secret(request: Request, call_next):
    if request.url.path.startswith("/ai/"):
        secret = request.headers.get("X-API-Secret", "")
        if secret != os.getenv("API_SECRET", ""):
            return JSONResponse(status_code=401, content={"error": "unauthorized"})
    return await call_next(request)
```

Set `API_SECRET` as a Railway environment variable and send it from the
Android app (hardcoded in BuildConfig, not in version control).
