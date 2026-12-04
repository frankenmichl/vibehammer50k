from datetime import datetime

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
    banned: bool = False,
) -> int:
    battle_ready, built, owned = max(0, battle_ready), max(0, built), max(0, owned)
    total = battle_ready + built + owned
    builds = clean_builds(builds)

    with json_lock:
        inv = load_inventory()
        factions = inv.setdefault("factions", {})
        f_entry = factions.setdefault(faction_id, {})   # may hold only a notebook or a unit list so far
        units_list = [u for u in f_entry.get("units", []) if u["unit_id"] != unit_id]

        if total > 0 or builds or notes.strip() or core or banned:
            entry = {
                "unit_id": unit_id,
                "name": unit_name,
                "models": {"battle_ready": battle_ready, "built": built, "owned": owned},
                "builds": builds,
                "notes": notes.strip(),
            }
            if core and not banned:  # starred: part of the core list the player wants to play
                entry["core"] = True
            if banned:  # never offered to the AI for this army
                entry["banned"] = True
            units_list.append(entry)

        units_list.sort(key=lambda x: x["name"])
        f_entry["units"] = units_list
        f_entry["updated"] = datetime.now().isoformat()  # for the overview's order (sub-second, so ties are rare)
        save_inventory(inv)
    return total


def add_custom_faction(faction_id: str, name: str, base: str | None, game: str | None = None,
                       game_faction: str | None = None) -> None:
    """Store an own army ("Flesh Tearers" based on "blood-angels"), or an army of
    another game: {"game": pack id, "game_faction": faction id in that pack}."""
    with json_lock:
        inv = load_inventory()
        entry = {"name": name, "game": game, "game_faction": game_faction} if game else {"name": name, "base": base}
        inv.setdefault("custom_factions", {})[faction_id] = entry
        save_inventory(inv)


# --- Game packs (other games) and app settings ----------------------------------------
# Stored in inventory.json, so backups and the daily snapshots include them.

def get_settings() -> dict:
    return {"other_games": False, **load_inventory().get("settings", {})}


def save_settings(changes: dict) -> dict:
    with json_lock:
        inv = load_inventory()
        inv.setdefault("settings", {}).update(changes)
        save_inventory(inv)
        return {"other_games": False, **inv["settings"]}


def get_model_contexts() -> dict[str, int]:
    """Context windows measured for local models (make context), by model name."""
    return dict(load_inventory().get("settings", {}).get("model_context") or {})


def save_model_context(model: str, num_ctx: int) -> None:
    with json_lock:
        inv = load_inventory()
        inv.setdefault("settings", {}).setdefault("model_context", {})[model] = int(num_ctx)
        save_inventory(inv)


def get_games() -> dict[str, dict]:
    return load_inventory().get("games", {})


def get_game(game_id: str) -> dict | None:
    return get_games().get(game_id)


def save_game(pack: dict) -> dict:
    """Store a (checked) pack under its game id, replacing one with the same id."""
    with json_lock:
        inv = load_inventory()
        inv.setdefault("games", {})[pack["game"]["id"]] = pack
        save_inventory(inv)
    return pack


def delete_game(game_id: str) -> None:
    """Remove a pack; armies of that game keep their counts but lose their unit list."""
    with json_lock:
        inv = load_inventory()
        inv.get("games", {}).pop(game_id, None)
        save_inventory(inv)


def army_game(faction_id: str) -> tuple[dict | None, dict | None]:
    """(pack, faction in it) of an army of another game, else (None, None)."""
    from game_packs import find_faction
    entry = load_inventory().get("custom_factions", {}).get(faction_id, {})
    pack = get_games().get(entry.get("game") or "")
    return (pack, find_faction(pack, entry.get("game_faction") or "")) if pack else (None, None)


def save_pack_unit(faction_id: str, name: str, section: str, unit_id: str | None = None,
                   sizes: list[dict] | None = None) -> dict:
    """Add a unit to (or change one in) the pack faction of an army of another
    game, from the inventory. Returns the unit."""
    from game_packs import PackError, clean_pack, find_faction, slug
    pack, faction = army_game(faction_id)
    if pack is None or faction is None:
        raise PackError("This army has no game pack.")
    name, section = " ".join(name.split()), " ".join(section.split())
    if any(u["name"].lower() == name.lower() and u["id"] != unit_id for u in faction["units"]):
        raise PackError(f"There already is a unit called '{name}'.")
    if unit_id is None:
        unit = {"id": slug(name, {u["id"] for u in faction["units"]}), "name": name, "section": section,
                "sizes": sizes or []}
        faction["units"].append(unit)
    else:
        unit = next((u for u in faction["units"] if u["id"] == unit_id), None)
        if unit is None:
            raise KeyError(unit_id)
        unit.update(name=name, section=section, **({"sizes": sizes} if sizes is not None else {}))
    pack = save_game(clean_pack(pack))
    return next(u for u in find_faction(pack, faction["id"])["units"] if u["id"] == unit["id"])


def delete_pack_unit(faction_id: str, unit_id: str) -> None:
    """Remove a unit from the army's pack faction, and this army's counts of it."""
    from game_packs import clean_pack
    pack, faction = army_game(faction_id)
    if pack is not None and faction is not None:
        faction["units"] = [u for u in faction["units"] if u["id"] != unit_id]
        save_game(clean_pack(pack))
    with json_lock:
        inv = load_inventory()
        entry = inv.get("factions", {}).get(faction_id, {})
        entry["units"] = [u for u in entry.get("units", []) if u.get("unit_id") != unit_id]
        save_inventory(inv)


def delete_custom_faction(faction_id: str) -> None:
    """Remove an own army together with its collection."""
    with json_lock:
        inv = load_inventory()
        inv.get("custom_factions", {}).pop(faction_id, None)
        inv.get("factions", {}).pop(faction_id, None)
        save_inventory(inv)


# "ai_rules": the player's own instructions for this army, always given to the AI.
NOTEBOOK_SECTIONS = ("scheme", "basing", "lore", "notes", "ai_rules")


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


def move_collection(source: str, target: str, allowed: set[str], with_notebook: bool) -> dict:
    """Move an army's collection into another army with the same models (e.g.
    Adeptus Astartes -> an own "Raptors" army based on Raven Guard).

    Units the target may field move over; counts, glued loadouts and notes are
    added to what the target already has, a star stays a star. Units the target
    may not field (another chapter's) stay where they are. The day's snapshot
    keeps the state before the move.
    """
    from backup import snapshot_before

    with json_lock:
        snapshot_before("inventory", "move")  # a move can be undone from ⚙️ Data
        inv = load_inventory()
        factions = inv.setdefault("factions", {})
        src = factions.get(source, {"units": []})
        dst = factions.setdefault(target, {"units": []})
        by_id = {u["unit_id"]: u for u in dst.get("units", [])}
        stay, moved, models = [], 0, 0
        for unit in src.get("units", []):
            if unit["unit_id"] not in allowed:
                stay.append(unit)
                continue
            counts = {k: max(0, int((unit.get("models") or {}).get(k, 0))) for k in ("battle_ready", "built", "owned")}
            have = by_id.get(unit["unit_id"])
            if have is None:
                have = {"unit_id": unit["unit_id"], "name": unit.get("name", unit["unit_id"]),
                        "models": {"battle_ready": 0, "built": 0, "owned": 0}, "builds": [], "notes": ""}
                dst["units"].append(have)
                by_id[unit["unit_id"]] = have
            for k, n in counts.items():
                have["models"][k] = have["models"].get(k, 0) + n
            have["builds"] = clean_builds(unit_builds(have) + unit_builds(unit))
            notes = [n for n in (have.get("notes", "").strip(), str(unit.get("notes") or "").strip()) if n]
            have["notes"] = " / ".join(dict.fromkeys(notes))
            if unit.get("core"):
                have["core"] = True
            have.pop("magnetized", None)
            have.pop("built_loadouts", None)
            moved += 1
            models += sum(counts.values())
        src["units"] = stay
        dst["units"].sort(key=lambda u: u["name"])

        notebook_moved = False
        if with_notebook and src.get("notebook"):
            mine, theirs = src.pop("notebook"), dst.get("notebook") or {}
            # Keep both texts where both armies wrote something.
            merged = {k: "\n\n".join(t for t in (str(theirs.get(k) or "").strip(), str(mine.get(k) or "").strip()) if t)
                      for k in NOTEBOOK_SECTIONS}
            dst["notebook"] = {**merged, "updated": mine.get("updated") or theirs.get("updated")}
            notebook_moved = True
        save_inventory(inv)
    return {"units": moved, "models": models, "stayed": [u.get("name", u["unit_id"]) for u in stay],
            "notebook": notebook_moved}
