import asyncio

import pytest
from fastapi.testclient import TestClient

from app import main, team
from app.team import FILE_BLOCK_RE, build_messages, run_turn, summarize_for_group

client = TestClient(main.app)

CODE_REPLY = (
    "Сделал главную и стили.\n\n"
    "### FILE: index.html\n```html\n<h1>Привет</h1>\n<p>x</p>\n```\n\n"
    "### FILE: css/style.css\n```css\nbody { margin: 0 }\n```\n\n[СДЕЛАНО]"
)


def test_build_messages_includes_task_plan_and_instruction():
    msgs = build_messages(
        {"kind": "execute", "task": "сайт", "plan": "1. шапка", "assignment": "верстка"}
    )
    assert msgs[0]["role"] == "system"
    assert "Матин" in msgs[0]["content"]
    assert "Forge Cloud" in msgs[0]["content"]
    assert "сайт" in msgs[1]["content"]
    assert "верстка" in msgs[1]["content"]
    assert "[СДЕЛАНО]" in msgs[1]["content"]


def test_build_messages_rejects_unknown_kind():
    with pytest.raises(ValueError):
        build_messages({"kind": "hack"})


def test_summary_lists_files_instead_of_code():
    summary = summarize_for_group(CODE_REPLY)
    assert "index.html" in summary and "css/style.css" in summary
    assert "<h1>" not in summary
    assert "Сделал главную" in summary


def test_file_regex_finds_both_files():
    found = [m.group("path") for m in FILE_BLOCK_RE.finditer(CODE_REPLY)]
    assert found == ["index.html", "css/style.css"]


def test_run_turn_posts_to_group_and_returns_full_text(monkeypatch):
    monkeypatch.setattr(team, "chat_sync", lambda *a, **k: CODE_REPLY)
    posted = []

    async def post(text):
        posted.append(text)

    result = asyncio.run(run_turn({"kind": "execute", "task": "сайт"}, post=post))
    assert result["text"] == CODE_REPLY
    assert result["posted"] is True
    assert posted and posted[0].startswith("⚒️ Forge Cloud")
    assert "<h1>" not in posted[0]


def test_run_turn_survives_post_failure(monkeypatch):
    monkeypatch.setattr(team, "chat_sync", lambda *a, **k: "[СОГЛАСЕН]")

    async def post(text):
        raise RuntimeError("telegram down")

    result = asyncio.run(run_turn({"kind": "review_plan", "task": "t"}, post=post))
    assert result["text"] == "[СОГЛАСЕН]"
    assert result["posted"] is False


def test_announce_false_stays_silent(monkeypatch):
    monkeypatch.setattr(team, "chat_sync", lambda *a, **k: "[СОГЛАСЕН]")
    posted = []

    async def post(text):
        posted.append(text)

    asyncio.run(run_turn({"kind": "review_plan", "task": "t", "announce": False}, post=post))
    assert posted == []


def test_endpoint_disabled_without_team_key(monkeypatch):
    monkeypatch.delenv("TEAM_KEY", raising=False)
    r = client.post("/team/turn", json={"kind": "review_plan", "task": "t"})
    assert r.status_code == 403


def test_endpoint_rejects_wrong_key(monkeypatch):
    monkeypatch.setenv("TEAM_KEY", "secret")
    r = client.post(
        "/team/turn",
        json={"kind": "review_plan", "task": "t"},
        headers={"X-Team-Key": "nope"},
    )
    assert r.status_code == 401
    r = client.post("/team/turn", json={"kind": "review_plan", "task": "t"})
    assert r.status_code == 401


def test_endpoint_happy_path(monkeypatch):
    monkeypatch.setenv("TEAM_KEY", "secret")
    monkeypatch.setattr(team, "chat_sync", lambda *a, **k: "[СОГЛАСЕН]\nок")
    r = client.post(
        "/team/turn",
        json={"kind": "review_plan", "task": "сайт", "plan": "1. шапка"},
        headers={"X-Team-Key": "secret"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["role"] == "forge"
    assert body["text"].startswith("[СОГЛАСЕН]")


def test_endpoint_unknown_kind_is_422(monkeypatch):
    monkeypatch.setenv("TEAM_KEY", "secret")
    r = client.post(
        "/team/turn",
        json={"kind": "hack", "task": "t"},
        headers={"X-Team-Key": "secret"},
    )
    assert r.status_code == 422


def test_knowledge_exchange_prompt_is_supported():
    msgs = build_messages({"kind": "knowledge_exchange", "task": "\u043e\u0431\u043c\u0435\u043d"})
    assert "\u043e\u0431\u043c\u0435\u043d" in msgs[1]["content"].lower()


def test_team_context_limits_are_bounded():
    from app import team
    assert team.MAX_TRANSCRIPT_CHARS <= 4000
    assert team.MAX_ARTIFACT_CHARS <= 16000



def test_generate_retries_413_with_compact_context(monkeypatch):
    calls = []
    def fake_chat(messages, temperature, max_tokens, timeout):
        calls.append((messages, max_tokens))
        if len(calls) == 1:
            raise RuntimeError("Groq API error 413: Request too large for model")
        return "compact retry succeeded"
    monkeypatch.setattr(team, "chat_sync", fake_chat)
    messages = [{"role": "user", "content": "x" * 12000}]
    result = asyncio.run(team._generate(messages, "execute"))
    assert result == "compact retry succeeded"
    assert len(calls) == 2
    assert calls[1][1] == 1200
    assert len(calls[1][0][0]["content"]) < len(messages[0]["content"])


# ---------- Forge не вмешивается в чужие команды в группе ----------

from types import SimpleNamespace as NS


class _Bot:
    async def me(self):
        return NS(id=777, username="Forge_Test_Bot")


def _msg(text, chat_type="supergroup", reply_from=None):
    reply = NS(from_user=NS(id=reply_from)) if reply_from else None
    return NS(text=text, chat=NS(type=chat_type), bot=_Bot(), reply_to_message=reply)


def test_group_ignores_team_command_and_plain_text():
    assert asyncio.run(main.addressed_to_me(_msg("/team сделай сайт"))) is False
    assert asyncio.run(main.addressed_to_me(_msg("сделай сайт и запушь"))) is False


def test_group_answers_when_mentioned_or_replied():
    assert asyncio.run(main.addressed_to_me(_msg("@forge_test_bot привет"))) is True
    assert asyncio.run(main.addressed_to_me(_msg("а это как?", reply_from=777))) is True
    assert asyncio.run(main.addressed_to_me(_msg("а это как?", reply_from=1))) is False


def test_private_chat_always_answered():
    assert asyncio.run(main.addressed_to_me(_msg("привет", chat_type="private"))) is True
