"""Telegram glue for MATIN CODER: /code, /sh, /stop and natural-language coding."""

import asyncio
import logging
import os
import re
import threading

from aiogram import types

from app.coding_agent import extract_repo, is_coding_intent, run_coding_task
from app.coding_workspace import CodingWorkspace, truncate_output

logger = logging.getLogger("MATIN.FORGE.CODING")

MAX_TG = 4000
CODING_TIMEOUT = float(os.getenv("MATIN_CODING_TIMEOUT", "900"))
SH_TIMEOUT = int(os.getenv("MATIN_SH_TIMEOUT", "90"))

_running: dict[int, threading.Event] = {}

WANTS_PUBLISH_RE = re.compile(
    r"(?i)\b(запуш\w*|пуш|push|закоммит\w*|коммит\w*|commit|репозитор\w*|"
    r"github|задеплой\w*|деплой\w*|deploy|опубликуй\w*)\b"
)


def _allowed_users() -> set[int]:
    raw = os.getenv("MATIN_ALLOWED_USER_IDS") or os.getenv("ALLOWED_USER_IDS") or ""
    ids: set[int] = set()
    for chunk in raw.split(","):
        chunk = chunk.strip()
        if chunk.isdigit():
            ids.add(int(chunk))
    return ids


def is_allowed(message: types.Message) -> bool:
    allowed = _allowed_users()
    if not allowed:
        return True
    user = message.from_user
    return bool(user and user.id in allowed)


def _chunks(text: str, size: int = MAX_TG) -> list[str]:
    text = text or ""
    if len(text) <= size:
        return [text]
    parts = []
    while text:
        parts.append(text[:size])
        text = text[size:]
    return parts


async def send_long(message: types.Message, text: str):
    text = text or ""
    if len(text) <= MAX_TG:
        try:
            await message.answer(text, parse_mode="Markdown")
            return
        except Exception:
            pass
    for chunk in _chunks(text):
        try:
            await message.answer(chunk)
        except Exception:
            logger.exception("не удалось отправить часть ответа")


def _parse_repo_arg(args: str) -> tuple[str, str]:
    args = (args or "").strip()
    if not args:
        return "", ""
    first, _, rest = args.partition(" ")
    if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", first):
        return first, rest.strip()
    return "", args


async def run_coding_flow(
    message: types.Message,
    task_text: str,
    repo: str = "",
    branch: str = "",
    publish=None,
    status: types.Message | None = None,
):
    if not is_allowed(message):
        await message.answer("⛔ Кодинг-агент доступен только разрешённым пользователям.")
        return
    task_text = (task_text or "").strip()
    if not task_text:
        await message.answer("Пустая задача. Пример: `/code напиши парсер RSS`", parse_mode="Markdown")
        return

    chat_id = message.chat.id
    if chat_id in _running:
        await message.answer("⏳ Кодинг-агент уже работает над задачей. `/stop` — остановить.")
        return

    branch = (branch or os.getenv("MATIN_CODING_BRANCH", "main")).strip() or "main"
    if publish is None:
        publish = bool(WANTS_PUBLISH_RE.search(task_text))
    allow_push = bool(repo) or bool(publish)

    event = threading.Event()
    _running[chat_id] = event
    if status is None:
        status = await message.answer("🧠 MATIN CODER: запускаю задачу...")

    loop = asyncio.get_running_loop()
    state = {"msg": status}

    def notify(text: str):
        async def _edit():
            try:
                await state["msg"].edit_text(truncate_output(text, MAX_TG))
            except Exception:
                pass

        try:
            asyncio.run_coroutine_threadsafe(_edit(), loop).result(timeout=30)
        except Exception:
            pass

    def should_cancel() -> bool:
        return event.is_set()

    try:
        worker = asyncio.create_task(
            asyncio.to_thread(
                run_coding_task,
                task_text,
                repo=repo,
                branch=branch,
                notify=notify,
                token=os.getenv("GITHUB_TOKEN", ""),
                allow_push=allow_push,
                should_cancel=should_cancel,
            )
        )
        try:
            result = await asyncio.wait_for(worker, timeout=CODING_TIMEOUT)
        except asyncio.TimeoutError:
            event.set()
            result = (
                "⏱️ **MATIN CODER: превышено время работы**\n\n"
                f"Задача: {task_text[:300]}\n"
                "Изменения остались в рабочей директории без коммита."
            )
    except Exception as e:
        logger.exception("coding flow failed")
        result = f"❌ **MATIN CODER: сбой**\n\n```\n{truncate_output(str(e), 800)}\n```"
    finally:
        _running.pop(chat_id, None)

    try:
        await state["msg"].edit_text(truncate_output(result.split("\n\n")[0], MAX_TG))
    except Exception:
        pass
    await send_long(message, result)


async def code_cmd(message: types.Message):
    if not is_allowed(message):
        await message.answer("⛔ Кодинг-агент доступен только разрешённым пользователям.")
        return
    args = (message.text or "").partition(" ")[2]
    repo, task_text = _parse_repo_arg(args)
    await run_coding_flow(message, task_text, repo=repo, publish=True)


async def sh_cmd(message: types.Message):
    if not is_allowed(message):
        await message.answer("⛔ Терминал доступен только разрешённым пользователям.")
        return
    cmd = (message.text or "").partition(" ")[2].strip()
    if not cmd:
        await message.answer("Пример: `/sh python -V`", parse_mode="Markdown")
        return
    status = await message.answer("🖥️ Выполняю команду...")
    name = os.getenv("MATIN_SHELL_WORKSPACE", "shell")
    token = os.getenv("GITHUB_TOKEN", "")

    def _run() -> str:
        ws = CodingWorkspace(name=name, token=token)
        res = ws.run(cmd, timeout=SH_TIMEOUT)
        return f"`$ {cmd}`\n```\n{truncate_output(res['output'] or '(пусто)', 3500)}\n```\nexit={res['exit_code']}"

    try:
        text = await asyncio.wait_for(asyncio.to_thread(_run), timeout=SH_TIMEOUT + 30)
    except asyncio.TimeoutError:
        text = f"⏱️ Команда не завершилась за {SH_TIMEOUT}с."
    except Exception as e:
        text = f"❌ Сбой: {e}"
    try:
        await status.edit_text(truncate_output(text, MAX_TG), parse_mode="Markdown")
    except Exception:
        await send_long(message, text)


async def stop_cmd(message: types.Message):
    event = _running.get(message.chat.id)
    if not event:
        await message.answer("Нечего останавливать.")
        return
    event.set()
    await message.answer("🛑 Останавливаю кодинг-задачу...")


async def handle_coding_text(message: types.Message) -> bool:
    """Run coding flow for natural text. Returns True when handled."""
    text = (message.text or "").strip()
    if not is_coding_intent(text):
        return False
    if not is_allowed(message):
        return False
    await run_coding_flow(message, text, repo=extract_repo(text))
    return True
