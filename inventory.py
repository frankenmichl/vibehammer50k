from config import INVENTORY_PATH
from storage import json_lock, read_json, write_json_atomic


def load_inventory() -> dict:
    with json_lock:
        return read_json(INVENTORY_PATH, {"factions": {}})


def save_inventory(data: dict) -> None:
    with json_lock:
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


def update_unit_inventory(
    faction_id: str,
    unit_id: str,
    unit_name: str,
    battle_ready: int,
    built: int,
    owned: int,
    magnetized: bool,
    built_loadouts: list[str],
    notes: str,
) -> int:
    battle_ready, built, owned = max(0, battle_ready), max(0, built), max(0, owned)
    total = battle_ready + built + owned
    clean_loadouts = sorted(set(w.strip() for w in built_loadouts if w.strip()))

    with json_lock:
        inv = load_inventory()
        factions = inv.setdefault("factions", {})
        f_entry = factions.setdefault(faction_id, {"units": []})
        units_list = [u for u in f_entry["units"] if u["unit_id"] != unit_id]

        if total > 0 or magnetized or clean_loadouts or notes.strip():
            units_list.append({
                "unit_id": unit_id,
                "name": unit_name,
                "models": {"battle_ready": battle_ready, "built": built, "owned": owned},
                "magnetized": magnetized,
                "built_loadouts": [] if magnetized else clean_loadouts,
                "notes": notes.strip(),
            })

        units_list.sort(key=lambda x: x["name"])
        f_entry["units"] = units_list
        save_inventory(inv)
    return total
