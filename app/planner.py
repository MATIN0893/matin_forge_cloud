"""Groq helpers: planning, chat replies and model discovery."""

import os

import httpx

SYSTEM_PLANNER = (
    "You are a planner that creates concise step-by-step instructions for a given task."
)
SYSTEM_ASSISTANT = "You are a helpful AI assistant that answers user queries concisely and accurately."


def _api_key() -> str:
    return os.getenv("GROQ_API_KEY", "")


def _endpoint() -> str:
    return os.getenv("GROQ_ENDPOINT", "https://api.groq.com/openai/v1/chat/completions")


def _model() -> str:
    return os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")


async def _chat(system: str, prompt: str) -> str:
    key = _api_key()
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set in environment")

    payload = {
        "model": _model(),
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.7,
        "max_tokens": 1024,
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            _endpoint(),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json=payload,
        )
    if response.status_code != 200:
        raise RuntimeError(f"Groq API error {response.status_code}: {response.text[:200]}")

    choices = response.json().get("choices", [])
    if not choices:
        raise RuntimeError("No choices returned from Groq API")
    return choices[0]["message"]["content"].strip()


async def generate_plan(prompt: str) -> str:
    """Generate a step-by-step plan for the given prompt."""
    return await _chat(SYSTEM_PLANNER, prompt)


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
