"""MATIN FORGE CLOUD — FastAPI service with Groq planning and a Telegram bot."""

import asyncio
import hmac
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from html import escape

import httpx
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from app import kb_sync, knowledge, learning
from app.broker import add_task, get_next_task
from app.coding_flow import code_cmd, handle_coding_text, sh_cmd, stop_cmd
from app.command_handler import execute_command
from app.owner import is_owner, owner_chat_id, owner_username
from app.planner import ask_groq, generate_plan, list_models
from app.scheduler import learning_enabled, learning_scheduler
from app.team import run_turn

load_dotenv()

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("MATIN.FORGE")

MODEL_NAME = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

_github_cache: dict = {"at": 0.0, "data": None}


def _github_probe() -> dict:
    token = os.getenv("GITHUB_TOKEN")
    if not token:
        return {"status": "no_token"}
    now = time.time()
    cached = _github_cache["data"]
    if cached and now - _github_cache["at"] < 60:
        return cached
    try:
        response = httpx.get(
            "https://api.github.com/user",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
            },
            timeout=5,
        )
        if response.status_code == 200:
            data = {"status": "ok", "username": response.json().get("login", "")}
        else:
            data = {"status": f"http_{response.status_code}"}
    except Exception as e:  # noqa: BLE001 - health must never raise
        data = {"status": "error", "detail": str(e)[:160]}
    _github_cache.update({"at": now, "data": data})
    return data


def build_revision() -> str:
    return (os.getenv("RENDER_GIT_COMMIT") or os.getenv("GIT_COMMIT") or "dev")[:12]


async def _send_html(message: types.Message, text: str) -> None:
    chunk = 3800
    for i in range(0, len(text), chunk):
        part = text[i : i + chunk]
        try:
            await message.answer(part, parse_mode="HTML")
        except Exception:
            await message.answer(part)


def _create_bot() -> Bot | None:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        logger.warning("TELEGRAM_BOT_TOKEN не задан — Telegram-бот отключён.")
        return None
    try:
        return Bot(token=token)
    except Exception:
        logger.exception("TELEGRAM_BOT_TOKEN некорректен — Telegram-бот отключён.")
        return None


bot = _create_bot()
dp = Dispatcher()
_bot_username = (os.getenv("TELEGRAM_BOT_USERNAME") or "").lstrip("@").casefold()


def _mentions_bot(text: str | None, username: str) -> bool:
    username = (username or "").lstrip("@").casefold()
    return bool(
        username
        and text
        and re.search(rf"(?<![\w])@{re.escape(username)}(?![\w])", text, re.IGNORECASE)
    )


def _telegram_message_allowed(message: types.Message, bot_username: str | None = None) -> bool:
    user = message.from_user
    if user is None or not is_owner(user.id, user.username):
        return False
    chat = message.chat
    if chat.type == "private":
        return True
    group_id = (os.getenv("GROUP_CHAT_ID") or "").strip()
    if chat.type not in {"group", "supergroup"} or not group_id or str(chat.id) != group_id:
        return False
    username = (bot_username or _bot_username).lstrip("@").casefold()
    return _mentions_bot(message.text, username)


class TelegramAccessMiddleware:
    """Silence all unaddressed/non-owner Telegram updates before handlers run."""

    async def __call__(self, handler, event: types.Message, data: dict):
        global _bot_username
        username = _bot_username
        if event.chat.type in {"group", "supergroup"} and not username:
            api_bot = data.get("bot") or bot
            if api_bot is not None:
                try:
                    me = await api_bot.get_me()
                    _bot_username = (me.username or "").lstrip("@").casefold()
                    username = _bot_username
                except Exception:
                    logger.exception("Не удалось определить username бота; групповые сообщения заблокированы.")
        if not _telegram_message_allowed(event, username):
            return None
        return await handler(event, data)


dp.message.outer_middleware(TelegramAccessMiddleware())


@dp.message(Command("start"))
async def start_cmd(message: types.Message):
    await message.answer("⚒️ MATIN FORGE CLOUD на связи! Система готова к работе 24/7.")


@dp.message(Command("status"))
async def status_cmd(message: types.Message):
    stats = knowledge.stats()
    await message.answer(
        "🧠 MATIN FORGE CLOUD — на связи!\n\n"
        f"• Хост: Render (24/7)\n"
        f"• Модель: {MODEL_NAME}\n"
        f"• Ревизия: {build_revision()}\n"
        f"• База знаний: {stats['knowledge']} записей, практик: {stats['practice']}\n"
        f"• Обучение: {'включено' if learning_enabled() else 'выключено'}\n"
        f"• Статус: активен\n\n"
        "Кодинг: /code <задача>, /sh <команда>, /stop — отмена\n"
        "Обучение: /learn, /knowledge [запрос], /report"
    )


@dp.message(Command("code"))
async def code_command(message: types.Message):
    await code_cmd(message)


@dp.message(Command("sh"))
async def sh_command(message: types.Message):
    await sh_cmd(message)


@dp.message(Command("stop"))
async def stop_command(message: types.Message):
    await stop_cmd(message)


@dp.message(Command("models"))
async def models_cmd(message: types.Message):
    try:
        models = await list_models()
        reply = "Доступные модели:\n" + "\n".join(models) if models else "⚠️ Нет доступных моделей."
    except RuntimeError as e:
        reply = f"⚠️ {e}"
    except httpx.HTTPError as e:
        reply = f"⚠️ Ошибка подключения к Groq: {e}"
    await message.answer(reply)


def _owner_only(message: types.Message) -> bool:
    user = message.from_user
    return bool(user and is_owner(user.id, user.username))


@dp.message(Command("learn"))
async def learn_cmd(message: types.Message):
    if not _owner_only(message):
        await message.answer("⛔ Обучение доступно только владельцу.")
        return
    status_msg = await message.answer("🧠 Запускаю цикл обучения...")
    try:
        result = await asyncio.to_thread(learning.run_daily_cycle)
        await asyncio.to_thread(kb_sync.push)
        text = learning.format_daily(result)
        await _send_html(message, text)
    except Exception as e:  # noqa: BLE001 - report exact failure to owner
        await status_msg.edit_text(f"⚠️ Цикл обучения не выполнен: {e}")
        return
    try:
        await status_msg.delete()
    except Exception:
        pass


@dp.message(Command("knowledge"))
async def knowledge_cmd(message: types.Message):
    if not _owner_only(message):
        await message.answer("⛔ База знаний доступна только владельцу.")
        return
    query = (message.text or "").partition(" ")[2].strip()
    entries = knowledge.search_knowledge(query, limit=10)
    if not entries:
        await message.answer("В базе знаний пока нет подходящих записей.")
        return
    lines = ["📚 <b>MATIN FORGE KNOWLEDGE BASE</b>", ""]
    for e in entries:
        lines.append(
            f"• <b>{escape(e['title'])}</b> [{escape(e['category'])}] — "
            f"{escape(e['status'])}, уровень {e['level']}"
        )
        lines.append(f"  {escape(e['summary'][:240])}")
        if e["source_url"]:
            lines.append(f"  {escape(e['source_url'])}")
    await _send_html(message, "\n".join(lines))


@dp.message(Command("report"))
async def report_cmd(message: types.Message):
    if not _owner_only(message):
        await message.answer("⛔ Отчёт доступен только владельцу.")
        return
    status_msg = await message.answer("📊 Формирую еженедельный отчёт...")
    try:
        report = await asyncio.to_thread(learning.weekly_report)
        await asyncio.to_thread(kb_sync.push)
        knowledge.set_meta("last_weekly_report", datetime.now(timezone.utc).isoformat(timespec="seconds"))
        await _send_html(message, report)
    except Exception as e:  # noqa: BLE001 - report exact failure to owner
        await status_msg.edit_text(f"⚠️ Отчёт не сформирован: {e}")
        return
    try:
        await status_msg.delete()
    except Exception:
        pass


async def addressed_to_me(message: types.Message) -> bool:
    """В группе отвечаем только на обращение: упоминание или ответ на нашу реплику.

    Команды (/team и др.) сюда не доходят: у них свои обработчики, а чужие команды игнорируем.
    """
    chat_type = getattr(message.chat, "type", "private")
    if chat_type == "private":
        return True
    text = message.text or ""
    if text.startswith("/"):
        return False
    try:
        me = await message.bot.me()
    except Exception:  # noqa: BLE001 - не знаем, кто мы: лучше промолчать
        return False
    username = (me.username or "").lower()
    if username and f"@{username}" in text.lower():
        return True
    reply = message.reply_to_message
    return bool(reply and reply.from_user and reply.from_user.id == me.id)


@dp.message()
async def handle_message(message: types.Message):
    if not message.text:
        return
    if not await addressed_to_me(message):
        return
    if await handle_coding_text(message):
        return
    status_msg = await message.answer("⏳ Генерирую ответ...")
    try:
        reply_text = await ask_groq(message.text)
    except RuntimeError as e:
        reply_text = f"⚠️ {e}"
    except httpx.HTTPError as e:
        reply_text = f"⚠️ Ошибка подключения к Groq: {e}"
    try:
        await status_msg.edit_text(reply_text)
    except Exception:
        await message.answer(reply_text)


async def _notify_startup() -> None:
    chat_id = os.getenv("GROUP_CHAT_ID")
    if bot is None or not chat_id:
        return
    try:
        await bot.send_message(
            int(chat_id),
            f"⚒️ MATIN FORGE CLOUD запущен и отвечает.\nРевизия: {build_revision()}",
        )
        logger.info("Стартовое сообщение отправлено в %s.", chat_id)
    except Exception:
        logger.exception("Не удалось отправить стартовое сообщение в Telegram.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    polling_task = None
    scheduler_task = None
    if bot is not None:
        polling_task = asyncio.create_task(dp.start_polling(bot))
        scheduler_task = asyncio.create_task(learning_scheduler(bot))
    yield
    for task in (polling_task, scheduler_task):
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
    if bot is not None:
        await bot.session.close()


app = FastAPI(title="MATIN FORGE CLOUD", version="2.0", lifespan=lifespan)


class PlanRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)


class TaskRequest(BaseModel):
    description: str = Field(min_length=1, max_length=2000)


class CommandRequest(BaseModel):
    command: str = Field(min_length=1, max_length=2000)


class TeamTurnRequest(BaseModel):
    kind: str = Field(min_length=1, max_length=32)
    task: str = Field(default="", max_length=8000)
    plan: str = Field(default="", max_length=12000)
    assignment: str = Field(default="", max_length=8000)
    artifact: str = Field(default="", max_length=60000)
    transcript: list[str] = Field(default_factory=list, max_length=60)
    announce: bool = True


async def _post_to_group(text: str) -> None:
    chat_id = os.getenv("GROUP_CHAT_ID")
    if bot is None or not chat_id:
        return
    await bot.send_message(int(chat_id), text[:4000])


@app.get("/")
@app.get("/health")
async def health():
    github = await asyncio.to_thread(_github_probe)
    try:
        stats = await asyncio.to_thread(knowledge.stats)
        kb = {
            "knowledge": stats["knowledge"],
            "practice": stats["practice"],
            "last_daily_run": knowledge.get_meta("last_daily_run", ""),
            "last_daily_notify": knowledge.get_meta("last_daily_notify", ""),
            "last_weekly_report": knowledge.get_meta("last_weekly_report", ""),
        }
    except Exception as e:  # noqa: BLE001 - health must report, not fail
        kb = {"knowledge": None, "practice": None, "kb_error": f"{type(e).__name__}: {e}"}
    return {
        "status": "ok",
        "service": "matin_forge_cloud",
        "revision": build_revision(),
        "model": MODEL_NAME,
        "telegram": "configured" if bot is not None else "no_token",
        "coding": "enabled",
        "learning": "enabled" if learning_enabled() else "disabled",
        "owner": "configured" if (owner_chat_id() or owner_username()) else "missing",
        **kb,
        "github": github.get("status", "unknown"),
        "github_user": github.get("username", ""),
    }


@app.get("/models")
async def models():
    try:
        return {"models": await list_models()}
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Groq request failed: {e}")


@app.post("/plan")
async def plan(request: PlanRequest):
    try:
        return {"plan": await generate_plan(request.prompt)}
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Groq request failed: {e}")


@app.post("/tasks", status_code=202)
async def create_task(request: TaskRequest):
    await add_task(request.description)
    return {"queued": True, "description": request.description}


@app.get("/tasks/next")
async def next_task():
    return {"task": await get_next_task()}


@app.post("/command")
async def command(
    request: CommandRequest,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
):
    expected = os.getenv("FORGE_API_KEY")
    if not expected:
        raise HTTPException(status_code=403, detail="FORGE_API_KEY is not configured")
    if x_api_key != expected:
        raise HTTPException(status_code=401, detail="Invalid API key")
    return {"output": await execute_command(request.command)}


@app.post("/team/turn")
async def team_turn(
    request: TeamTurnRequest,
    x_team_key: str | None = Header(default=None, alias="X-Team-Key"),
):
    expected = os.getenv("TEAM_KEY")
    if not expected:
        raise HTTPException(status_code=403, detail="TEAM_KEY is not configured")
    if not x_team_key or not hmac.compare_digest(x_team_key, expected):
        raise HTTPException(status_code=401, detail="Invalid team key")
    try:
        return await run_turn(request.model_dump(), post=_post_to_group)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
