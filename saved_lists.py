"""Generated army lists, kept so they aren't lost with the next generation.

Every list the builder produces is saved automatically with what it was
built for (army, opponent, points, collection mode, AI model). The newest
HISTORY_PER_ARMY per army are kept; lists the player keeps (★, optionally
named) are never pruned. Stored in <data>/lists.json and part of backups.
"""
import uuid
from datetime import datetime

import config
from storage import json_lock, read_json, write_json_atomic

HISTORY_PER_ARMY = 50
LISTS_PATH = config.DATA_DIR / "lists.json"


def _load() -> list[dict]:
    return read_json(LISTS_PATH, {"lists": []}).get("lists", [])


def _save(lists: list[dict]) -> None:
    from backup import snapshot_before_write

    snapshot_before_write("lists")
    write_json_atomic(LISTS_PATH, {"lists": lists})


def _summary(entry: dict) -> dict:
    result = entry.get("result") or {}
    return {
        "id": entry["id"],
        "created": entry["created"],
        "faction_id": entry["faction_id"],
        "opponent_faction": entry.get("opponent_faction"),
        "name": entry.get("name") or "",
        "pinned": bool(entry.get("pinned")),
        "points": result.get("total_points"),
        "points_limit": result.get("points_limit"),
        "valid": bool(result.get("valid")),
        "detachments": [d.get("name") for d in result.get("detachments") or []],
        "units": len(result.get("units") or []),
        "model": entry.get("model"),
        "explained": bool(entry.get("explanation")),
        "edited": bool(entry.get("edited_from")) or entry.get("model") == "manual",
    }


def save_list(params: dict, result: dict) -> str | None:
    """Keep a generated list; returns its id (None for an empty result)."""
    if not result.get("units"):
        return None
    entry = {
        "id": uuid.uuid4().hex[:12],
        "created": datetime.now().isoformat(timespec="seconds"),
        **{k: params.get(k) for k in ("faction_id", "opponent_faction", "opponent_notes", "points_limit",
                                      "inventory_mode", "provider", "model", "detachments", "force_disposition",
                                      "edited_from")},
        "name": "",
        "pinned": False,
        "result": result,
        "explanation": None,
    }
    with json_lock:
        lists = [entry, *_load()]
        # Prune: per army, keep pinned lists and the newest HISTORY_PER_ARMY others.
        seen: dict[str, int] = {}
        kept = []
        for item in lists:
            if not item.get("pinned"):
                seen[item["faction_id"]] = seen.get(item["faction_id"], 0) + 1
                if seen[item["faction_id"]] > HISTORY_PER_ARMY:
                    continue
            kept.append(item)
        _save(kept)
    return entry["id"]


def list_lists(faction_id: str | None = None) -> list[dict]:
    """Newest first; pinned lists first within that."""
    items = [_summary(e) for e in _load() if not faction_id or e["faction_id"] == faction_id]
    return sorted(items, key=lambda s: (s["pinned"], s["created"]), reverse=True)


def get_list(list_id: str) -> dict | None:
    return next((e for e in _load() if e["id"] == list_id), None)


def update_list(list_id: str, changes: dict) -> dict | None:
    with json_lock:
        lists = _load()
        entry = next((e for e in lists if e["id"] == list_id), None)
        if entry is None:
            return None
        if "name" in changes:
            entry["name"] = str(changes["name"] or "")[:80]
        if "pinned" in changes:
            entry["pinned"] = bool(changes["pinned"])
        if "explanation" in changes:
            entry["explanation"] = changes["explanation"]
        _save(lists)
    return entry


def delete_list(list_id: str) -> bool:
    with json_lock:
        lists = _load()
        remaining = [e for e in lists if e["id"] != list_id]
        if len(remaining) == len(lists):
            return False
        _save(remaining)
    return True


def delete_lists_of(faction_id: str) -> None:
    """Used when an own army is deleted."""
    with json_lock:
        lists = _load()
        remaining = [e for e in lists if e["faction_id"] != faction_id]
        if len(remaining) != len(lists):
            _save(remaining)
