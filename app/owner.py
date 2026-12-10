"""Owner authorization and destination helpers (code-level, not prompt-level)."""

import os


def _parse_ids(*names: str) -> list[int]:
    ids: list[int] = []
    for name in names:
        for chunk in (os.getenv(name) or "").split(","):
            chunk = chunk.strip()
            if chunk.lstrip("-").isdigit():
                value = int(chunk)
                if value not in ids:
                    ids.append(value)
    return ids


def allowed_ids() -> set[int]:
    return set(_parse_ids("MATIN_ALLOWED_USER_IDS", "ALLOWED_USER_IDS"))


def owner_ids() -> set[int]:
    explicit = _parse_ids("MATIN_OWNER_ID", "OWNER_ID")
    return set(explicit) if explicit else allowed_ids()


def is_owner(user_id: int | None) -> bool:
    return user_id is not None and int(user_id) in owner_ids()


def is_allowed(user_id: int | None) -> bool:
    ids = allowed_ids() | owner_ids()
    return user_id is not None and int(user_id) in ids


def owner_chat_id() -> int | None:
    explicit = _parse_ids("MATIN_OWNER_ID", "OWNER_ID")
    if explicit:
        return explicit[0]
    ids = _parse_ids("MATIN_ALLOWED_USER_IDS", "ALLOWED_USER_IDS")
    return ids[0] if ids else None
