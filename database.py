import json
import sqlite3
from contextlib import closing

from config import DB_PATH


class DatabaseMissingError(RuntimeError):
    pass


def get_connection() -> sqlite3.Connection:
    if not DB_PATH.exists():
        raise DatabaseMissingError(f"{DB_PATH.name} not found. Build it first with 'make db'.")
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


def format_stats(stats_json: str) -> str:
    """Compact datasheet line, e.g. 'M10 T5 Sv3+ 4++ W3 Ld6+ OC2'."""
    try:
        profiles = json.loads(stats_json) or []
    except Exception:
        return ""
    parts = []
    for p in profiles[:2]:
        if not isinstance(p, dict):
            continue
        line = f"M{p.get('M', '-')} T{p.get('T', '-')} Sv{p.get('Sv', '-')}+"
        if p.get("invuln_sv"):
            line += f" {p['invuln_sv']}++"
        line += f" W{p.get('W', '-')} Ld{p.get('Ld', '-')}+ OC{p.get('OC', '-')}"
        parts.append(line)
    return " / ".join(parts)


def fetch_all_faction_ids() -> list[str]:
    with closing(get_connection()) as conn:
        rows = conn.execute(
            "SELECT DISTINCT faction_id FROM units WHERE faction_id != '' ORDER BY faction_id"
        ).fetchall()
    return [r[0] for r in rows]


def fetch_units_for_faction(faction_id: str) -> list[dict]:
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """SELECT id, name, keywords, points_json, stats_json, warlord_eligible, supreme_commander,
                      restricted_to
               FROM units WHERE faction_id = ? ORDER BY name""",
            (faction_id,),
        ).fetchall()
        weapon_rows = conn.execute(
            """SELECT unit_id, name, profile, range, attacks, skill, strength, ap, damage, keywords
               FROM weapons WHERE faction_id = ? ORDER BY unit_id, name, profile""",
            (faction_id,),
        ).fetchall()

    weapons_by_unit: dict[str, list[str]] = {}
    weapon_names_by_unit: dict[str, list[str]] = {}
    for w_uid, w_name, w_prof, w_rng, w_atk, w_skill, w_str, w_ap, w_dmg, w_kw in weapon_rows:
        label = w_name if w_prof in ("", w_name) else f"{w_name} [{w_prof}]"
        kw = f",{w_kw}" if w_kw else ""
        weapons_by_unit.setdefault(w_uid, []).append(
            f"{label}(R:{w_rng},A:{w_atk},{w_skill},S:{w_str},AP:{w_ap},D:{w_dmg}{kw})"
        )
        names = weapon_names_by_unit.setdefault(w_uid, [])
        if w_name and w_name not in names:
            names.append(w_name)

    units = []
    for u_id, name, keywords, points_json, stats_json, warlord_eligible, supreme, restricted_to in rows:
        units.append({
            "unit_id": u_id,
            "name": name,
            "keywords": keywords or "",
            "point_options": parse_points_options(points_json),
            "raw_points": points_json,
            "stats": format_stats(stats_json),
            "weapons": weapons_by_unit.get(u_id, []),
            "weapon_names": weapon_names_by_unit.get(u_id, []),
            "warlord_eligible": bool(warlord_eligible),
            "supreme_commander": bool(supreme),
            "restricted_to": restricted_to or "",
        })
    return units


def fetch_detachments_for_faction(faction_id: str) -> list[dict]:
    with closing(get_connection()) as conn:
        rows = conn.execute(
            "SELECT id, name, detachment_points, force_dispositions FROM detachments WHERE faction_id = ? ORDER BY name",
            (faction_id,),
        ).fetchall()
    return [
        {
            "id": r[0],
            "name": r[1],
            "detachment_points": r[2],
            "force_dispositions": json.loads(r[3] or "[]"),
        }
        for r in rows
    ]


def fetch_enhancements_for_faction(faction_id: str) -> list[dict]:
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """SELECT id, detachment_id, detachment, name, points, restrictions, description
               FROM enhancements WHERE faction_id = ? ORDER BY detachment, points""",
            (faction_id,),
        ).fetchall()
    return [
        {
            "id": r[0],
            "detachment_id": r[1],
            "detachment": r[2],
            "name": r[3],
            "points": int(r[4] or 0),
            "restrictions": r[5] or "",
            "description": r[6] or "",
        }
        for r in rows
    ]


def fetch_leader_attachments() -> dict[str, list[str]]:
    """leader unit id -> unit ids it may lead."""
    with closing(get_connection()) as conn:
        rows = conn.execute("SELECT leader_id, bodyguard_id FROM leader_attachments").fetchall()
    result: dict[str, list[str]] = {}
    for leader_id, bodyguard_id in rows:
        result.setdefault(leader_id, []).append(bodyguard_id)
    return result


def fetch_datasheets(faction_id: str, unit_ids: list[str]) -> dict[str, dict]:
    """Profiles, weapon profiles and abilities of the given units, for showing
    compact datasheets: {unit_id: {"profiles": [...], "weapons": [...], "abilities": [...]}}."""
    ids = list(dict.fromkeys(unit_ids))
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    sheets = {u: {"profiles": [], "weapons": [], "abilities": []} for u in ids}
    with closing(get_connection()) as conn:
        for unit_id, stats_json in conn.execute(
            f"SELECT id, stats_json FROM units WHERE faction_id = ? AND id IN ({marks})", (faction_id, *ids)
        ):
            try:
                profiles = json.loads(stats_json) or []
            except ValueError:
                profiles = []
            sheets[unit_id]["profiles"] = [p for p in profiles if isinstance(p, dict)]
        for row in conn.execute(
            f"""SELECT unit_id, profile, name, type, range, attacks, skill, strength, ap, damage, keywords
                FROM weapons WHERE faction_id = ? AND unit_id IN ({marks}) ORDER BY unit_id, type DESC, name, profile""",
            (faction_id, *ids),
        ):
            sheets[row[0]]["weapons"].append(dict(zip(
                ("profile", "name", "type", "range", "attacks", "skill", "strength", "ap", "damage", "keywords"), row[1:])))
        for unit_id, name, phases, description in conn.execute(
            f"""SELECT unit_id, name, phases, description FROM abilities
                WHERE faction_id = ? AND unit_id IN ({marks}) ORDER BY unit_id, name""",
            (faction_id, *ids),
        ):
            sheets[unit_id]["abilities"].append({"name": name, "phases": phases, "description": description})
    return {u: s for u, s in sheets.items() if s["profiles"] or s["weapons"]}
