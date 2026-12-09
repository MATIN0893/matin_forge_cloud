# MATIN FORGE Cloud

Asynchronous FastAPI service that generates step-by-step plans with the Groq API, keeps a lightweight in-memory task queue, and runs as a Telegram bot on Render.

## Features
- **Planner** – `/plan` returns a Groq-generated plan.
- **Task Broker** – in-memory async queue for task descriptions.
- **Command Handler** – runtime command execution behind an API key.
- **Telegram bot** – `/start`, `/status`, `/models` and free-text replies.
- **Docker + Render** – `Dockerfile` and `render.yaml` included.
- **CI** – ruff + pytest on every push, plus a 10-minute keepalive ping.

## Local Run
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # fill in GROQ_API_KEY / TELEGRAM_BOT_TOKEN
uvicorn app.main:app --reload
```
API: `http://127.0.0.1:8000` (`/docs` for OpenAPI).

## Endpoints
| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Liveness probe with build revision and model name. |
| POST | `/plan` | `{ "prompt": "..." }` → `{ "plan": "..." }`. |
| POST | `/tasks` | `{ "description": "..." }` → queues a task (202). |
| GET | `/tasks/next` | Returns the next task or `null`. |
| POST | `/command` | `{ "command": "..." }` → output. Requires `X-API-Key: $FORGE_API_KEY`; disabled if the key is unset. |

## Telegram
| Command | Reply |
|---------|-------|
| `/start` | Greeting. |
| `/status` | Host, model, revision and state. |
| `/models` | Models available to the Groq key. |
| any text | Groq answer. |

On startup the bot posts a short "в строю" message to `GROUP_CHAT_ID` when that variable is set.

## Environment
| Variable | Required | Purpose |
|----------|----------|---------|
| `GROQ_API_KEY` | yes | Groq chat completions. |
| `GROQ_MODEL` | no | Default `openai/gpt-oss-120b`. |
| `GROQ_ENDPOINT` | no | Override the Groq chat URL. |
| `TELEGRAM_BOT_TOKEN` | no | Enables the Telegram bot. |
| `GROUP_CHAT_ID` | no | Chat that receives the startup message. |
| `FORGE_API_KEY` | for `/command` | Guards command execution. |

## Deploy on Render
1. Push to `main`; Render auto-deploys the web service `matin-forge-cloud`.
2. Set `GROQ_API_KEY`, `TELEGRAM_BOT_TOKEN`, `GROUP_CHAT_ID`, `FORGE_API_KEY` in **Environment**.
3. Health check path is `/health`; `/health` also reports `revision` so a deploy can be verified.

## Tests
```bash
pip install -r requirements.txt ruff pytest
ruff check .
pytest -q
```

## License
MIT © MATIN Team

