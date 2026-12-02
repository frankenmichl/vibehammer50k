import config
from config import META_PATH
from storage import json_lock, read_json, write_json_atomic


def load_meta_guides() -> dict:
    """The player's meta briefing, or the one shipped with the app until they save their own."""
    with json_lock:
        if META_PATH.exists() or META_PATH == config.DEFAULT_META_PATH:
            return read_json(META_PATH, {})
        return read_json(config.DEFAULT_META_PATH, {})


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
    with json_lock:
        guides = load_meta_guides()
        guides[faction_id] = meta_data
        write_json_atomic(META_PATH, guides)
