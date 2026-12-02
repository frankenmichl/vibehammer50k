from config import INVENTORY_PATH
from storage import json_lock, read_json, write_json_atomic


def load_inventory() -> dict:
    with json_lock:
        return read_json(INVENTORY_PATH, {"factions": {}})


def save_inventory(data: dict) -> None:
    from backup import snapshot_before_write

    with json_lock:
        snapshot_before_write("inventory")  # first change of the day keeps the old state
        write_json_atomic(INVENTORY_PATH, data)


def get_faction_model_counts(inv: dict) -> dict[str, int]:
    counts = {}
    for f_id, f_data in inv.get("factions", {}).items():
        total = sum(
            u.get("models", {}).get("battle_ready", 0)
            + u.get("models", {}).get("built", 0)
            + u.get("models", {}).get("owned", 0)
            for u in f_data.get("units", [])
        )
        counts[f_id] = total
    return counts


# A unit's built models are described as build groups, e.g. Lokhust Heavy
# Destroyers: [{"count": 1, "magnetized": True, "weapons": []},
#              {"count": 2, "magnetized": False, "weapons": ["Gauss destructor"]}].
# Models not covered by any group have an unrecorded (unrestricted) loadout.


def clean_builds(builds: list[dict]) -> list[dict]:
    """Drop empty groups, normalise weapons and merge identical groups."""
    merged: dict[tuple, int] = {}
    for g in builds or []:
        count = int(g.get("count") or 0)
        magnetized = bool(g.get("magnetized"))
        weapons = () if magnetized else tuple(sorted({str(w).strip() for w in g.get("weapons") or [] if str(w).strip()}))
        if count <= 0 or (not magnetized and not weapons):
            continue
        merged[(magnetized, weapons)] = merged.get((magnetized, weapons), 0) + count
    return [
        {"count": count, "magnetized": magnetized, "weapons": list(weapons)}
        for (magnetized, weapons), count in sorted(merged.items(), key=lambda kv: (not kv[0][0], kv[0][1]))
    ]


def unit_builds(entry: dict) -> list[dict]:
    """Build groups of an inventory entry, converting the old whole-unit
    'magnetized' / 'built_loadouts' fields."""
    if "builds" in entry:
        return clean_builds(entry["builds"])
    models = entry.get("models", {})
    built = models.get("battle_ready", 0) + models.get("built", 0)
    if entry.get("magnetized"):
        return clean_builds([{"count": built, "magnetized": True}])
    if entry.get("built_loadouts"):
        return clean_builds([{"count": built, "weapons": entry["built_loadouts"]}])
    return []


def describe_builds(builds: list[dict]) -> str:
    return ", ".join(
        f"{g['count']}x magnetized" if g["magnetized"] else f"{g['count']}x [{', '.join(g['weapons'])}]"
        for g in builds
    )


def models_for_loadout(builds: list[dict], built_models: int, loadout: str) -> int:
    """How many of the built models can field `loadout`: magnetized ones, ones
    whose glued weapons are named in it, and ones without a recorded build."""
    text = loadout.lower()
    recorded = sum(g["count"] for g in builds)
    fitting = sum(
        g["count"] for g in builds
        if g["magnetized"] or any(w.lower() in text for w in g["weapons"])
    )
    return fitting + max(0, built_models - recorded)


def update_unit_inventory(
    faction_id: str,
    unit_id: str,
    unit_name: str,
    battle_ready: int,
    built: int,
    owned: int,
    builds: list[dict],
    notes: str,
    core: bool = False,
) -> int:
    battle_ready, built, owned = max(0, battle_ready), max(0, built), max(0, owned)
    total = battle_ready + built + owned
    builds = clean_builds(builds)

    with json_lock:
        inv = load_inventory()
        factions = inv.setdefault("factions", {})
        f_entry = factions.setdefault(faction_id, {"units": []})
        units_list = [u for u in f_entry["units"] if u["unit_id"] != unit_id]

        if total > 0 or builds or notes.strip() or core:
            entry = {
                "unit_id": unit_id,
                "name": unit_name,
                "models": {"battle_ready": battle_ready, "built": built, "owned": owned},
                "builds": builds,
                "notes": notes.strip(),
            }
            if core:  # starred: part of the core list the player wants to play
                entry["core"] = True
            units_list.append(entry)

        units_list.sort(key=lambda x: x["name"])
        f_entry["units"] = units_list
        save_inventory(inv)
    return total


def add_custom_faction(faction_id: str, name: str, base: str) -> None:
    """Store an own army ("Flesh Tearers" based on "blood-angels")."""
    with json_lock:
        inv = load_inventory()
        inv.setdefault("custom_factions", {})[faction_id] = {"name": name, "base": base}
        save_inventory(inv)


def delete_custom_faction(faction_id: str) -> None:
    """Remove an own army together with its collection."""
    with json_lock:
        inv = load_inventory()
        inv.get("custom_factions", {}).pop(faction_id, None)
        inv.get("factions", {}).pop(faction_id, None)
        save_inventory(inv)


NOTEBOOK_SECTIONS = ("scheme", "basing", "lore", "notes")


def get_notebook(faction_id: str) -> dict:
    """An army's hobby notebook: colour scheme, basing, lore and free notes."""
    book = load_inventory().get("factions", {}).get(faction_id, {}).get("notebook", {})
    return {**{k: "" for k in NOTEBOOK_SECTIONS}, "updated": None, **book}


def save_notebook(faction_id: str, sections: dict, updated: str) -> dict:
    with json_lock:
        inv = load_inventory()
        entry = inv.setdefault("factions", {}).setdefault(faction_id, {"units": []})
        book = {k: str(sections.get(k) or "") for k in NOTEBOOK_SECTIONS}
        if any(v.strip() for v in book.values()):
            entry["notebook"] = {**book, "updated": updated}
        else:
            entry.pop("notebook", None)
        save_inventory(inv)
    return get_notebook(faction_id)
