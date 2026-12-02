from config import META_PATH
from storage import json_lock, read_json, write_json_atomic


def load_meta_guides() -> dict:
    with json_lock:
        return read_json(META_PATH, {})


def get_faction_meta(faction_id: str) -> dict:
    """A faction's meta briefing; a Space Marine chapter without its own falls
    back to the Adeptus Astartes one."""
    from factions import parent_of

    guides = load_meta_guides()
    if faction_id not in guides and parent_of(faction_id) in guides:
        faction_id = parent_of(faction_id)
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
