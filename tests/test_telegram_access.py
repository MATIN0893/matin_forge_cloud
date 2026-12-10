from types import SimpleNamespace

from app import main


def _message(chat_type="supergroup", chat_id=-1003721047183, user_id=5079072619,
             username="MATIN_0893", text="hello @MatinForgeCloud"):
    return SimpleNamespace(
        from_user=SimpleNamespace(id=user_id, username=username),
        chat=SimpleNamespace(type=chat_type, id=chat_id),
        text=text,
    )


def test_group_plain_text_is_ignored(monkeypatch):
    monkeypatch.setenv("GROUP_CHAT_ID", "-1003721047183")
    assert not main._telegram_message_allowed(_message(text="привет"), "MatinForgeCloud")


def test_group_owner_mention_is_allowed(monkeypatch):
    monkeypatch.setenv("GROUP_CHAT_ID", "-1003721047183")
    assert main._telegram_message_allowed(_message(), "MatinForgeCloud")


def test_group_non_owner_mention_is_ignored(monkeypatch):
    monkeypatch.setenv("GROUP_CHAT_ID", "-1003721047183")
    assert not main._telegram_message_allowed(_message(user_id=123, username="other"), "MatinForgeCloud")


def test_group_other_chat_is_ignored(monkeypatch):
    monkeypatch.setenv("GROUP_CHAT_ID", "-1003721047183")
    assert not main._telegram_message_allowed(_message(chat_id=-100999), "MatinForgeCloud")


def test_private_owner_can_message_without_mention(monkeypatch):
    assert main._telegram_message_allowed(_message("private", 5079072619, text="status"), "")


def test_startup_broadcast_is_not_scheduled():
    import inspect
    source = inspect.getsource(main.lifespan)
    assert "_notify_startup" not in source
