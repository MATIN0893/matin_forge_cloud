# MATIN FORGE Cloud

Asynchronous FastAPI service that generates step-by-step plans with the Groq API, keeps a lightweight in-memory task queue, and runs as a Telegram bot on Render.

## Features
- **Planner** – `/plan` returns a Groq-generated plan.
- **Task Broker** – in-memory async queue for task descriptions.
- **Command Handler** – runtime command execution behind an API key.
- **Coding agent** – `/code` and `/sh`: real terminal, files, git, tests and GitHub push.
- **Continuous learning** – daily cycle studies sources, stores them in a SQLite knowledge base with level/status/practice, and persists it to the `kb-data` branch.
- **Owner-only control** – `/learn`, `/knowledge` and `/report` are restricted to the owner id.
- **Weekly report** – every Sunday the bot sends a 10-section report to the owner.
- **Telegram bot** – `/start`, `/status`, `/models`, `/code`, `/sh`, `/learn`, `/knowledge`, `/report`, `/stop` and free-text replies.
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
| `/code [owner/repo] <task>` | Coding agent: writes code, runs it, tests it, commits and pushes. |
| `/sh <command>` | Runs a shell command in the persistent coder workspace. |
| `/stop` | Stops the running coding task. |
| `/learn` | Owner-only: runs the learning cycle now. |
| `/knowledge [query]` | Owner-only: searches the knowledge base. |
| `/report` | Owner-only: sends the weekly report now. |
| any text | Groq answer; "напиши…/создай…" starts the coding agent. |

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
| `GITHUB_TOKEN` | for push | PAT with `Contents: Read & Write` (classic: `repo`). |
| `MATIN_ALLOWED_USER_IDS` | no | Comma-separated Telegram user ids allowed to use `/code` and `/sh`; empty allows everyone. |
| `MATIN_OWNER_ID` | no | Owner id for learning commands and reports; falls back to the first allowed id. |
| `MATIN_LEARNING_ENABLED` | no | `0` disables the learning scheduler, default enabled. |
| `MATIN_LEARNING_INTERVAL_HOURS` | no | Hours between daily cycles, default 20. |
| `MATIN_LEARNING_SOURCES` | no | Comma-separated source URLs overriding the default list. |
| `MATIN_KB_PATH` / `MATIN_DATA_DIR` | no | SQLite location; defaults to `data/forge_knowledge.db`. |
| `MATIN_KB_REPO` / `MATIN_KB_BRANCH` | no | Persistence branch, default `MATIN0893/matin_forge_cloud` and `kb-data`. |
| `MATIN_SCHEDULER_TICK` | no | Scheduler tick seconds, default 300. |
| `MATIN_CODING_MAX_STEPS` | no | Coding-loop steps, default 18. |
| `MATIN_CODING_TIMEOUT` | no | Whole-task timeout in seconds, default 900. |
| `MATIN_WORKSPACE_DIR` | no | Coder workspace root, default `/tmp/matin-workspace`. |

## Deploy on Render
1. Push to `main`; Render auto-deploys the web service `matin-forge-cloud`.
2. Set `GROQ_API_KEY`, `TELEGRAM_BOT_TOKEN`, `GROUP_CHAT_ID`, `FORGE_API_KEY`, `GITHUB_TOKEN` in **Environment**.
3. Health check path is `/health`; `/health` also reports `revision` and coding/GitHub state so a deploy can be verified.

## Tests
```bash
pip install -r requirements.txt ruff pytest
ruff check .
pytest -q
```

## License
MIT © MATIN Team

