"""Командный режим: Forge Cloud как участник команды Meta Agent.

Meta Agent вызывает POST /team/turn. Forge генерирует ответ своим LLM и
сам публикует его в группе своим токеном (так в группе видны реплики разных ботов),
а полный текст возвращает Meta.
"""

import asyncio
import logging
import re
from typing import Awaitable, Callable, Optional

from app.planner import chat_sync
from app.team_prompts import (
    ASSISTANT_PREFIX,
    FILE_FORMAT,
    FORGE_ROLE,
    KIND_INSTRUCTIONS,
    TEAM_COMMON,
)

logger = logging.getLogger("MATIN.FORGE.TEAM")

ROLE = "forge"
MAX_TRANSCRIPT_CHARS = 9000
MAX_ARTIFACT_CHARS = 24000
MAX_FIELD_CHARS = 8000
GROUP_POST_LIMIT = 3500

FILE_BLOCK_RE = re.compile(
    r"^###\s*FILE:\s*(?P<path>[^\n]+?)\s*\n```[^\n]*\n(?P<body>.*?)\n```",
    re.DOTALL | re.MULTILINE,
)

PostFn = Callable[[str], Awaitable[None]]


def _clip(text: str, limit: int) -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return text[:limit] + "\n…[обрезано]"


def build_messages(payload: dict) -> list[dict]:
    kind = payload.get("kind", "")
    if kind not in KIND_INSTRUCTIONS:
        raise ValueError(f"unknown kind: {kind}")

    system = TEAM_COMMON + "\n" + FORGE_ROLE + "\n" + FILE_FORMAT
    parts = [f"ЗАДАЧА МАТИНА:\n{_clip(payload.get('task', ''), MAX_FIELD_CHARS)}"]
    if payload.get("plan"):
        parts.append(f"ТЕКУЩИЙ ПЛАН:\n{_clip(payload['plan'], MAX_FIELD_CHARS)}")
    if payload.get("assignment"):
        parts.append(f"ТВОЁ ЗАДАНИЕ:\n{_clip(payload['assignment'], MAX_FIELD_CHARS)}")
    transcript = payload.get("transcript") or []
    if transcript:
        joined = "\n".join(str(line) for line in transcript)
        parts.append(f"ПЕРЕПИСКА КОМАНДЫ (последнее):\n{joined[-MAX_TRANSCRIPT_CHARS:]}")
    if payload.get("artifact"):
        parts.append(f"РЕЗУЛЬТАТ ДЛЯ ПРОВЕРКИ / ПРАВОК:\n{_clip(payload['artifact'], MAX_ARTIFACT_CHARS)}")
    parts.append("ЧТО НУЖНО СЕЙЧАС:\n" + KIND_INSTRUCTIONS[kind])

    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


def summarize_for_group(text: str) -> str:
    """В группу уходит коротко: пояснение + список файлов, а не весь код."""
    files = list(FILE_BLOCK_RE.finditer(text))
    if not files:
        return _clip(text.strip(), GROUP_POST_LIMIT)
    intro = text[: files[0].start()].strip()
    outro = text[files[-1].end():].strip()
    listing = "\n".join(
        f"• {m.group('path').strip()} ({len(m.group('body').splitlines())} строк)" for m in files
    )
    pieces = [p for p in (intro, "Файлы:\n" + listing, outro) if p]
    return _clip("\n\n".join(pieces), GROUP_POST_LIMIT)


async def _generate(messages: list[dict]) -> str:
    last_error: Optional[Exception] = None
    for attempt in range(2):
        try:
            return await asyncio.to_thread(
                chat_sync, messages, 0.3, 6000, 100.0
            )
        except Exception as e:  # noqa: BLE001 - отдаём Meta читаемую ошибку
            last_error = e
            text = str(e)
            if attempt == 0 and ("429" in text or "rate" in text.lower()):
                await asyncio.sleep(20)
                continue
            break
    raise RuntimeError(f"LLM недоступен: {last_error}")


async def run_turn(payload: dict, post: Optional[PostFn] = None) -> dict:
    """Один ход Forge Cloud. Возвращает {"role", "text", "posted"}."""
    messages = build_messages(payload)
    text = await _generate(messages)
    posted = False
    if post is not None and payload.get("announce", True):
        try:
            await post(f"{ASSISTANT_PREFIX[ROLE]}:\n{summarize_for_group(text)}")
            posted = True
        except Exception:  # noqa: BLE001 - публикация не должна ронять ход
            logger.exception("Не удалось опубликовать реплику Forge в группе.")
    return {"role": ROLE, "text": text, "posted": posted}
