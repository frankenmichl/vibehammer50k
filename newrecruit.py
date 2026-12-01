"""Read New Recruit JSON exports, e.g. an opponent's list.

Import only: New Recruit's own import needs its internal ids for every unit,
detachment, battle size and option (a roster with names only loads empty or
with errors), so the app does not export to New Recruit. For entering a list
there or in the GW app by hand, use the text export.
"""
import json

from list_builder import _dataset


def from_newrecruit(text: str) -> dict:
    """Read a New Recruit JSON export into a plain list for the UI and prompts.
    wh40kdc's converter carries names, points and structure, never rules text."""
    from wh40kdc.imports import import_newrecruit

    try:
        json.loads(text)
    except ValueError as e:
        raise ValueError("That is not a New Recruit JSON export (export the list as \"json\" in New Recruit).") from e
    roster = import_newrecruit(text, _dataset())
    units = []
    for u in roster.get("units") or []:
        ref = u["ref"]
        enh = u.get("enhancement")
        lead = u.get("leader_attachment") or {}
        units.append({
            "unit_id": ref.get("id") if ref.get("resolved") else None,
            "name": ref.get("raw_name"),
            "models": u.get("model_count"),
            "points": (u.get("points") or 0) + (u.get("enhancement_points") or 0),
            "is_warlord": bool(u.get("is_warlord")),
            "enhancement": enh.get("raw_name") if enh else None,
            "leads": (lead.get("bodyguard_ref") or {}).get("raw_name"),
            "wargear": [w["ref"]["raw_name"] for w in u.get("wargear") or []],
        })
    points = roster.get("points") or {}
    return {
        "name": roster.get("name") or "",
        "faction_id": roster.get("faction_id"),
        "detachments": [d["ref"]["raw_name"] for d in roster.get("detachments") or []],
        "battle_size": roster.get("battle_size"),
        "points": points.get("total_computed") or points.get("total_reported"),
        "points_limit": points.get("declared_limit"),
        "units": units,
        "unresolved": [u["name"] for u in units if not u["unit_id"]],
    }


def describe_list(parsed: dict) -> str:
    """A compact text version, e.g. for the opponent notes in the prompt."""
    lines = [f"{parsed.get('name') or 'Army list'}: {parsed.get('faction_id')}, "
             f"{' + '.join(parsed.get('detachments') or [])}, {parsed.get('points')} pts"]
    for u in parsed.get("units") or []:
        extra = []
        if u.get("is_warlord"):
            extra.append("Warlord")
        if u.get("enhancement"):
            extra.append(u["enhancement"])
        if u.get("leads"):
            extra.append(f"leads {u['leads']}")
        lines.append(f"- {u['models']}x {u['name']}" + (f" ({', '.join(extra)})" if extra else ""))
    return "\n".join(lines)
