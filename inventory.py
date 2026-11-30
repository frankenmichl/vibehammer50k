import json
from config import INVENTORY_PATH


def load_inventory() -> dict:
    if not INVENTORY_PATH.exists():
        return {"factions": {}}
    with open(INVENTORY_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_inventory(data: dict) -> None:
    with open(INVENTORY_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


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
    inv = load_inventory()
    factions = inv.setdefault("factions", {})
    f_entry = factions.setdefault(faction_id, {"units": []})
    units_list = [u for u in f_entry["units"] if u["unit_id"] != unit_id]

    total = max(0, battle_ready) + max(0, built) + max(0, owned)
    clean_loadouts = sorted(set(w.strip() for w in built_loadouts if w.strip()))

    if total > 0 or magnetized or clean_loadouts or notes.strip():
        units_list.append({
            "unit_id": unit_id,
            "name": unit_name,
            "models": {
                "battle_ready": max(0, battle_ready),
                "built": max(0, built),
                "owned": max(0, owned),
            },
            "magnetized": magnetized,
            "built_loadouts": [] if magnetized else clean_loadouts,
            "notes": notes.strip(),
        })

    units_list.sort(key=lambda x: x["name"])
    f_entry["units"] = units_list
    save_inventory(inv)
    return total
