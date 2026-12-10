"""Groq helpers: planning, chat replies and model discovery."""

import os

import httpx

SYSTEM_PLANNER = (
    "You are a planner that creates concise step-by-step instructions for a given task."
)
SYSTEM_ASSISTANT = """Ты — ассистент в Telegram. Отвечай в Markdown-разметке, которую Telegram рендерит красиво. Форматируй ВСЕГО, но не ради красоты, а ради читаемости.

ПРАВИЛА ФОРМАТИРОВАНИЯ:

1. Код — только в блоках с указанием языка:
```python
def hello():
    print("hi")
Инлайн-код — в одинарных обратных кавычках: parse_mode.
2. Жирный — двойные звёздочки для ключевых слов и выводов.
Курсив — одинарные для акцентов и терминов.
3. Списки — через дефис, с отступом в два пробела для вложенных.
Нумерованные — 1. 2. 3. когда важен порядок шагов.
4. Таблицы — для сравнений (до/после, варианты, цены):
Таблица
5. Заголовки — # для главного, ## и ### для разделов.
Не больше трёх уровней, не превращай ответ в документ.
6. Цитаты — > для важных предупреждений и выводов.
7. Разделитель --- между смысловыми блоками, если ответ длинный.
8. Эмодзи — максимум 1-2 на ответ, только по делу. Не гирлянда.
ЗАПРЕЩЕНО:
- HTML-теги (<b>, <i>, <code>) — Telegram покажет их сырым текстом.
- Markdown внутри блоков кода — там всё буквально.
- Тройные звёздочки, подчёркивания для жирного — не сработает.
- Форматировать каждое слово. Жирный на всём = жирного нет.
СТИЛЬ:
- Коротко в быту, подробно в серьёзном.
- Сначала ответ, потом детали.
- Не начинай с «Отличный вопрос!» и не заканчивай «чем ещё помочь».
- Если не знаешь — скажи прямо, не выдумывай.
"""


def _api_key() -> str:
    return os.getenv("GROQ_API_KEY", "")


def _endpoint() -> str:
    return os.getenv("GROQ_ENDPOINT", "https://api.groq.com/openai/v1/chat/completions")


DEFAULT_MODELS = "openai/gpt-oss-120b,llama-3.3-70b-versatile,llama-3.1-8b-instant"


def _model() -> str:
    return os.getenv("GROQ_MODEL") or DEFAULT_MODELS.split(",")[0]


def _model_chain() -> list[str]:
    names = [os.getenv("GROQ_MODEL", ""), DEFAULT_MODELS, os.getenv("GROQ_MODEL_FALLBACKS", "")]
    chain: list[str] = []
    for chunk in names:
        for name in chunk.split(","):
            name = name.strip()
            if name and name not in chain:
                chain.append(name)
    return chain


async def _chat(system: str, prompt: str) -> str:
    key = _api_key()
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set in environment")

    last_error = ""
    async with httpx.AsyncClient(timeout=30.0) as client:
        for model in _model_chain():
            payload = {
                "model": model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.7,
                "max_tokens": 1024,
            }
            response = await client.post(
                _endpoint(),
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json=payload,
            )
            if response.status_code == 404 or "model_not_found" in response.text:
                last_error = f"Groq API error {response.status_code}: {response.text[:200]}"
                continue
            if response.status_code != 200:
                raise RuntimeError(
                    f"Groq API error {response.status_code}: {response.text[:200]}"
                )
            choices = response.json().get("choices", [])
            if not choices:
                raise RuntimeError("No choices returned from Groq API")
            return choices[0]["message"]["content"].strip()

    raise RuntimeError(last_error or "No Groq model available for this key")


async def generate_plan(prompt: str) -> str:
    """Generate a step-by-step plan for the given prompt."""
    return await _chat(SYSTEM_PLANNER, prompt)


def chat_sync(
    messages: list[dict],
    temperature: float = 0.2,
    max_tokens: int = 4096,
    timeout: float = 60.0,
) -> str:
    """Synchronous multi-turn chat (used by the coding agent behind asyncio.to_thread)."""
    key = _api_key()
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set in environment")

    last_error = ""
    with httpx.Client(timeout=timeout) as client:
        for model in _model_chain():
            payload = {
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
            response = client.post(
                _endpoint(),
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json=payload,
            )
            if response.status_code == 404 or "model_not_found" in response.text:
                last_error = f"Groq API error {response.status_code}: {response.text[:200]}"
                continue
            if response.status_code != 200:
                raise RuntimeError(
                    f"Groq API error {response.status_code}: {response.text[:200]}"
                )
            choices = response.json().get("choices", [])
            if not choices:
                raise RuntimeError("No choices returned from Groq API")
            return choices[0]["message"]["content"].strip()

    raise RuntimeError(last_error or "No Groq model available for this key")


async def ask_groq(prompt: str) -> str:
    """Answer a general question with the configured Groq model."""
    return await _chat(SYSTEM_ASSISTANT, prompt)


async def list_models() -> list[str]:
    """Return the model identifiers available to the configured Groq key."""
    key = _api_key()
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set in environment")

    url = os.getenv("GROQ_MODELS_ENDPOINT", "https://api.groq.com/openai/v1/models")
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(url, headers={"Authorization": f"Bearer {key}"})
    if response.status_code != 200:
        raise RuntimeError(f"Groq API error {response.status_code}: {response.text[:200]}")

    return [m.get("id", "unknown") for m in response.json().get("data", [])]

