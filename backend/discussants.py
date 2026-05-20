"""Discussant configuration store.

A "discussant" is one participant in the council process — either a council
member (Stage 1 answer + Stage 2 review), the chairman (Stage 3 synthesis),
or the title generator. Fields mirror slark's `Agent` schema where it makes
sense, trimmed to what the cursor-agent CLI can actually honor.

Persistence: a single JSON file at `data/discussants.json`. No database — we
favor "git-friendly + grep-able" over query power. The file is read on every
request, which is fine at this scale and avoids stale-cache bugs.

Seeded on first run with the three-vendor council we shipped in config.py.
"""

import json
import os
import threading
import uuid
from typing import Any, Dict, List, Literal, Optional, TypedDict


Role = Literal["council", "chairman", "title"]
Mode = Literal["ask", "plan", "default"]

STORE_PATH = os.path.join("data", "discussants.json")

_lock = threading.Lock()


class Discussant(TypedDict):
    id: str
    name: str
    role: Role
    model: str
    description: str
    mode: Mode
    timeout: int
    enabled: bool
    env_vars: Dict[str, str]
    created_at: float


_DEFAULTS: List[Dict[str, Any]] = [
    {
        "name": "GPT-5.5",
        "role": "council",
        "model": "gpt-5.5-medium",
        "description": "",
        "mode": "ask",
        "timeout": 180,
        "enabled": True,
        "env_vars": {},
    },
    {
        "name": "Claude Sonnet 4.6",
        "role": "council",
        "model": "claude-4.6-sonnet-medium",
        "description": "",
        "mode": "ask",
        "timeout": 180,
        "enabled": True,
        "env_vars": {},
    },
    {
        "name": "Composer 2.5",
        "role": "council",
        "model": "composer-2.5",
        "description": "",
        "mode": "ask",
        "timeout": 180,
        "enabled": True,
        "env_vars": {},
    },
    {
        "name": "Chairman GPT-5.5",
        "role": "chairman",
        "model": "gpt-5.5-medium",
        "description": (
            "You are the Chairman of an LLM Council. Synthesize the council's "
            "individual responses and peer rankings into a single, comprehensive, "
            "accurate final answer that represents the council's collective wisdom."
        ),
        "mode": "ask",
        "timeout": 240,
        "enabled": True,
        "env_vars": {},
    },
    {
        "name": "Title Generator",
        "role": "title",
        "model": "composer-2.5-fast",
        "description": "",
        "mode": "ask",
        "timeout": 60,
        "enabled": True,
        "env_vars": {},
    },
]


def _ensure_store_dir() -> None:
    os.makedirs(os.path.dirname(STORE_PATH), exist_ok=True)


def _load_raw() -> List[Dict[str, Any]]:
    if not os.path.exists(STORE_PATH):
        return []
    try:
        with open(STORE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _save_raw(items: List[Dict[str, Any]]) -> None:
    _ensure_store_dir()
    tmp_path = STORE_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, STORE_PATH)


def _normalize(item: Dict[str, Any]) -> Discussant:
    import time
    return {
        "id": item.get("id") or str(uuid.uuid4()),
        "name": (item.get("name") or "").strip() or "Unnamed",
        "role": item.get("role") if item.get("role") in ("council", "chairman", "title") else "council",
        "model": (item.get("model") or "").strip() or "composer-2.5",
        "description": (item.get("description") or ""),
        "mode": item.get("mode") if item.get("mode") in ("ask", "plan", "default") else "ask",
        "timeout": int(item.get("timeout") or 180),
        "enabled": bool(item.get("enabled", True)),
        "env_vars": item.get("env_vars") or {},
        "created_at": float(item.get("created_at") or time.time()),
    }


def seed_if_empty() -> None:
    """Populate the store with the default council on first ever run."""
    with _lock:
        if _load_raw():
            return
        seeded = [_normalize(d) for d in _DEFAULTS]
        _save_raw(seeded)


def list_all() -> List[Discussant]:
    seed_if_empty()
    return [_normalize(it) for it in _load_raw()]


def get(discussant_id: str) -> Optional[Discussant]:
    for d in list_all():
        if d["id"] == discussant_id:
            return d
    return None


def list_by_role(role: Role) -> List[Discussant]:
    return [d for d in list_all() if d["role"] == role]


def list_enabled_by_role(role: Role) -> List[Discussant]:
    return [d for d in list_by_role(role) if d["enabled"]]


def create(payload: Dict[str, Any]) -> Discussant:
    with _lock:
        items = _load_raw()
        new_item = _normalize({**payload, "id": str(uuid.uuid4())})
        items.append(new_item)
        _save_raw(items)
        return new_item


def update(discussant_id: str, payload: Dict[str, Any]) -> Optional[Discussant]:
    with _lock:
        items = _load_raw()
        for i, it in enumerate(items):
            if it.get("id") == discussant_id:
                # Merge: allow partial updates from the UI without dropping
                # fields the form did not touch (e.g. created_at, id).
                merged = {**it, **payload, "id": discussant_id}
                items[i] = _normalize(merged)
                _save_raw(items)
                return items[i]
        return None


def delete(discussant_id: str) -> bool:
    with _lock:
        items = _load_raw()
        kept = [it for it in items if it.get("id") != discussant_id]
        if len(kept) == len(items):
            return False
        _save_raw(kept)
        return True
