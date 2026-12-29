# DayFlow AI Backend

FastAPI backend and context-aware AI coach for **DayFlow**, a personal habit and workout tracker. Built with Neon PostgreSQL, SQLAlchemy ORM, Google GenAI Function Calling, and PIN-based JWT authentication.

## Key Features

- **Context-Aware AI Coach (`app/agent.py`):** Injects a live PostgreSQL snapshot into the system prompt before each response: Tashkent date/time (UTC+5), active streak, today's pending/completed/skipped habits, historical completion rates, exact missed items per day, and active workout targets.
- **Structured Function Calling (`app/tools.py`):** Controlled multi-step tool loop (`MAX_TOOL_STEPS = 5`, `MAX_HISTORY_MESSAGES = 12`) with manual tool execution and `db.rollback()` recovery on errors.
- **Analytics Hygiene:** Separates unfinished today from historical multi-day rates, distinguishes recorded vs. empty days, and exposes exact `missed_by_date` data so the LLM reports verified logs rather than guessing.
- **Resilient LLM Calls:** Automatic retry with backoff (`429`, `500`, `502`, `503`, `504`), optional fallback model rotation, and structured `TransientAIError` handling (HTTP 503).
- **Authentication & Protection:** Server-side PIN verification and PyJWT tokens (30-day persistence), sliding-window rate limiting, and CORS configuration.

## Architecture

```text
React + Vite Frontend (Cloudflare Workers & Pages, PinGate JWT)
        |
        v
FastAPI Backend (Render) <---> Neon PostgreSQL (SQLAlchemy ORM)
        |
        v
Google Gemini API (google-genai SDK, Function Calling + Retry/Fallback)
```

## AI Agent Tools

| Tool | Purpose |
| --- | --- |
| `get_today_overview` | Returns today's active habits, completion/skip status, and active workouts. |
| `log_daily_item` | Marks an active habit as done, undone, or `skipped` for today or a past `YYYY-MM-DD` date. |
| `update_workout_plan` | Updates an existing exercise target or creates one in the current active week (EN/UZ day aliases). |
| `get_stats_summary` | Computes streak, recorded vs. total-day completion rates, `empty_dates`, and `missed_by_date` (1-90 days). |

## Project Structure

```text
app/
  __init__.py
  agent.py      # Live context injection, retry/fallback loop, chat history
  database.py   # SQLAlchemy engine & session setup
  main.py       # FastAPI routes, CORS, rate limits, error handling
  models.py     # Habit, DailyLog, WorkoutPlan, ChatMessage models
  schemas.py    # Request/response schemas
  security.py   # PIN verification & JWT helpers
  seed.py       # Initial seed script
  sync_v2.py    # Database sync script
  tools.py      # Live DB snapshot builder & Gemini Function Calling tools
requirements.txt
```

## Configuration

Create a `.env` file locally (never commit it). AI variables used in `app/agent.py`:

- `GEMINI_API_KEY` - Google AI Studio API key
- `GEMINI_MODEL` - Primary model (default: `gemini-3.5-flash-lite`)
- `GEMINI_FALLBACK_MODELS` - Optional comma-separated backup models for 429/503 failovers

See `app/database.py`, `app/security.py`, and `app/main.py` for database URL, PIN/JWT secret, and CORS origin variable names.

## Local Setup (Python 3.13)

```bash
python -m venv venv
# Windows PowerShell: .\venv\Scripts\Activate.ps1
# macOS/Linux:        source venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

## Deployment & Limitations

- Hosted on **Render** with **Neon PostgreSQL** and paired with a **React + Vite** client on **Cloudflare Workers & Pages** (private, PIN-gated; no demo credentials exposed).
- Dynamic habit creation/archiving via AI is not yet implemented as a tool (currently limited to logging existing active habits and updating/creating workouts).
- Planned next: `.env.example` template, automated tests for `tools.py` date/streak math, and a dynamic `add_habit` tool synced with the frontend.
