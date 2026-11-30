import json
from config import META_PATH


def load_meta_guides() -> dict:
    if not META_PATH.exists():
        return {}
    with open(META_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def get_faction_meta(faction_id: str) -> dict:
    guides = load_meta_guides()
    return guides.get(
        faction_id,
        {
            "preferred_detachments": [],
            "core_combos": [],
            "avoid_units": [],
        },
    )


def save_faction_meta(faction_id: str, meta_data: dict) -> None:
    guides = load_meta_guides()
    guides[faction_id] = meta_data
    with open(META_PATH, "w", encoding="utf-8") as f:
        json.dump(guides, f, indent=2, ensure_ascii=False)
