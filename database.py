import json
import sqlite3
from config import DB_PATH


def get_connection() -> sqlite3.Connection:
    return sqlite3.connect(DB_PATH)


def parse_points_options(points_json_str: str) -> list[dict]:
    """Parses 11th-edition 40kdc point tiers including models_max and unit_count_min."""
    try:
        data = json.loads(points_json_str)
    except Exception:
        return []

    if not isinstance(data, list):
        return []

    options = []
    for entry in data:
        if not isinstance(entry, dict) or "cost" not in entry:
            continue
        cost = int(entry["cost"])
        m_min = int(entry.get("models", 1))
        m_max = int(entry.get("models_max") or m_min)
        uc_min = int(entry.get("unit_count_min") or 1)
        uc_max = int(entry.get("unit_count_max") or 99)

        options.append({
            "models_min": m_min,
            "models": m_max,
            "points": cost,
            "unit_count_min": uc_min,
            "unit_count_max": uc_max,
        })

    return sorted(options, key=lambda x: (x["unit_count_min"], x["models"], x["points"]))


def fetch_all_faction_ids() -> list[str]:
    conn = get_connection()
    cur = conn.cursor()
    rows = cur.execute(
        "SELECT DISTINCT faction_id FROM units WHERE faction_id != '' ORDER BY faction_id"
    ).fetchall()
    conn.close()
    return [r[0] for r in rows]


def fetch_units_for_faction(faction_id: str) -> list[dict]:
    conn = get_connection()
    cur = conn.cursor()
    rows = cur.execute(
        "SELECT id, name, keywords, points_json, stats_json FROM units WHERE faction_id = ? ORDER BY name",
        (faction_id,),
    ).fetchall()

    weapon_rows = cur.execute(
        """SELECT w.unit_id, w.name, w.range, w.attacks, w.strength, w.ap, w.damage
           FROM weapons w JOIN units u ON w.unit_id = u.id
           WHERE u.faction_id = ?""",
        (faction_id,),
    ).fetchall()
    conn.close()

    weapons_by_unit: dict[str, list[str]] = {}
    weapon_names_by_unit: dict[str, list[str]] = {}
    for w_uid, w_name, w_rng, w_atk, w_str, w_ap, w_dmg in weapon_rows:
        weapons_by_unit.setdefault(w_uid, []).append(
            f"{w_name}(R:{w_rng},A:{w_atk},S:{w_str},AP:{w_ap},D:{w_dmg})"
        )
        if w_name and w_name not in weapon_names_by_unit.get(w_uid, []):
            weapon_names_by_unit.setdefault(w_uid, []).append(w_name)

    units = []
    for u_id, name, keywords, points_json, stats_json in rows:
        opts = parse_points_options(points_json)
        units.append({
            "unit_id": u_id,
            "name": name,
            "keywords": keywords or "",
            "point_options": opts,
            "raw_points": points_json,
            "stats": stats_json,
            "weapons": weapons_by_unit.get(u_id, []),
            "weapon_names": weapon_names_by_unit.get(u_id, []),
        })
    return units


def fetch_enhancements_for_faction(faction_id: str) -> list[dict]:
    """Fetches faction enhancements from SQLite or falls back to wh40kdc detachments."""
    conn = get_connection()
    cur = conn.cursor()
    try:
        rows = cur.execute(
            "SELECT id, detachment, name, points, description FROM enhancements WHERE faction_id = ? ORDER BY points",
            (faction_id,),
        ).fetchall()
    except sqlite3.OperationalError:
        rows = []
    conn.close()

    if rows:
        return [
            {
                "id": r[0],
                "detachment": r[1],
                "name": r[2],
                "points": int(r[3]),
                "description": r[4],
            }
            for r in rows
        ]

    try:
        from wh40kdc import Dataset
        ds = Dataset.embedded()
        results = []
        for det in getattr(ds, "detachments", []):
            f_obj = getattr(det, "faction", None)
            if getattr(f_obj, "id", "") != faction_id:
                continue
            det_name = getattr(det, "name", "")
            for idx, enh in enumerate(getattr(det, "enhancements", [])):
                e_name = getattr(enh, "name", "")
                pts = int(getattr(enh, "points", getattr(enh, "cost", 0)) or 0)
                desc = (
                    enh.describe()
                    if hasattr(enh, "describe")
                    else str(getattr(enh, "description", ""))
                )
                if e_name and pts > 0:
                    results.append({
                        "id": getattr(enh, "id", f"{det_name}_{idx}"),
                        "detachment": det_name,
                        "name": e_name,
                        "points": pts,
                        "description": desc,
                    })
        return sorted(results, key=lambda x: x["points"])
    except Exception:
        return []
