import config
from config import META_PATH
from storage import json_lock, read_json, write_json_atomic


def _editing_shipped_file() -> bool:
    """Running from source without a data directory: edits go straight into the
    shipped meta_guides.json (as before)."""
    return META_PATH == config.DEFAULT_META_PATH


def load_meta_guides() -> dict:
    """The shipped meta briefing with the player's own edits on top. The player's
    file only holds the factions they edited, so updates to the shipped
    briefing still reach every other faction."""
    with json_lock:
        shipped = read_json(config.DEFAULT_META_PATH, {})
        if _editing_shipped_file():
            return shipped
        return {**shipped, **read_json(META_PATH, {})}


def get_faction_meta(faction_id: str) -> dict:
    """A faction's meta briefing; an own army without its own falls back to its
    base, a Space Marine chapter to the Adeptus Astartes one."""
    from factions import parent_of, rules_faction

    guides = load_meta_guides()
    # Own armies fall back to their base, chapters to Adeptus Astartes.
    for candidate in (faction_id, rules_faction(faction_id), parent_of(rules_faction(faction_id))):
        if candidate in guides:
            faction_id = candidate
            break
    return guides.get(
        faction_id,
        {
            "preferred_detachments": [],
            "core_combos": [],
            "avoid_units": [],
        },
    )


def save_faction_meta(faction_id: str, meta_data: dict) -> None:
    from backup import snapshot_before_write

    with json_lock:
        if _editing_shipped_file():
            guides = read_json(META_PATH, {})
        else:
            guides = read_json(META_PATH, {}) if META_PATH.exists() else {}
        guides[faction_id] = meta_data
        snapshot_before_write("meta")
        write_json_atomic(META_PATH, guides)
