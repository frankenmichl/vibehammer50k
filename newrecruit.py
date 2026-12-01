"""New Recruit JSON: the one exchange format for lists.

Export turns a generated list into New Recruit's JSON (a BattleScribe-shaped
roster); import reads a New Recruit JSON export. Both go through wh40kdc's
converters, which carry names, points and structure only, never rules text.
"""
import json

from list_builder import _dataset


def _ref(entity_id: str, name: str) -> dict:
    return {"id": entity_id, "raw_name": name, "resolved": True, "candidates": []}


def to_newrecruit_json(result: dict, faction_id: str, name: str = "") -> str:
    """Serialize a list from /api/generate as New Recruit JSON."""
    from wh40kdc.export import export_roster

    units = result.get("units") or []
    names = {u["unit_id"]: u["name"] for u in units}
    roster_units = []
    for u in units:
        enh = u.get("enhancement") or None
        enh_points = enh.get("points") if enh else None
        roster_units.append({
            "ref": _ref(u["unit_id"], u["name"]),
            "model_count": u["models"],
            # Our points include the enhancement; the roster lists it separately.
            "points": u["points"] - (enh_points or 0),
            "is_warlord": bool(u.get("is_warlord")),
            "enhancement": _ref(enh["id"], enh["name"]) if enh else None,
            "enhancement_points": enh_points,
            # Loadouts are free text from the model, so no structured wargear.
            "wargear": [],
            "leader_attachment": (
                {"bodyguard_ref": _ref(u["attached_to"], names.get(u["attached_to"], u["attached_to"])),
                 "role": "leader", "provisional": False}
                if u.get("attached_to") else None
            ),
        })
    roster = {
        "name": name or f"Vibehammer {faction_id} {result.get('total_points', '')} pts".strip(),
        "source": {"format": "vibehammer50k"},
        "faction_id": faction_id,
        "detachments": [
            {"ref": _ref(_detachment_id(d["name"], faction_id), d["name"]), "dp_cost": d.get("detachment_points")}
            for d in result.get("detachments") or []
        ],
        "battle_size": result.get("battle_size"),
        "force_disposition": result.get("force_disposition"),
        "points": {"declared_limit": result.get("points_limit"), "total_computed": result.get("total_points")},
        "units": roster_units,
    }
    return export_roster(roster, "newrecruit-json")


def _detachment_id(name: str, faction_id: str) -> str:
    for d in _dataset().detachments:
        if d["name"] == name and d.get("faction_id") == faction_id:
            return d["id"]
    return name.lower().replace(" ", "-")


def from_newrecruit(text: str) -> dict:
    """Read a New Recruit JSON export into a plain list for the UI and prompts."""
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
