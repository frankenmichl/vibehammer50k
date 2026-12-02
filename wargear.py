"""Readable wargear options per unit, from wh40kdc's unit compositions.

For each unit: which model types it has ("1-2 Nob, 9-18 Boy"), what each model
type may choose between ("Boy: Big shoota / Burna / Rokkit launcha / Shoota"),
and the caps on special weapons ("Big shoota: max 1 at 10+ models, 2 at 20+").
Shown on the list cards and in the editor, and given to the model so it writes
legal loadouts. Wargear itself is still free text in lists.
"""
from contextlib import closing
from functools import lru_cache

from factions import dataset, unit_faction


def _weapon_names(unit_id: str) -> dict[str, str]:
    import database

    with closing(database.get_connection()) as conn:
        return {wid: name for wid, name in conn.execute(
            "SELECT DISTINCT weapon_id, name FROM weapons WHERE unit_id = ?", (unit_id,))}


def _pretty(weapon_id: str, names: dict[str, str], unit_id: str) -> str:
    if weapon_id in names:
        return names[weapon_id]
    from factions import wargear_names
    if weapon_id in wargear_names():
        return wargear_names()[weapon_id]
    # Ids are often "<weapon>-<unit id>": strip the unit, make it readable.
    base = weapon_id[: -len(unit_id) - 1] if weapon_id.endswith("-" + unit_id) else weapon_id
    return base.replace("-", " ").capitalize()


def _choice(items: list[dict], names: dict[str, str], unit_id: str) -> str:
    """[{id, count}, ...] -> "Kombi-rokkit + Power klaw" (or "nothing")."""
    if not items:
        return "nothing"
    return " + ".join((f"{i['count']}x " if i.get("count", 1) > 1 else "") + _pretty(i["id"], names, unit_id)
                      for i in items)


def _caps(breakpoints: list[dict]) -> str:
    """[{models: 10, choices: 1}, {models: 20, choices: 2}] -> "max 1 at 10+ models, 2 at 20+ models";
    [{models: 0, choices: 1}, {models: 6, choices: 2}] -> "max 1, 2 at 6+ models"."""
    parts = []
    for bp in sorted(breakpoints, key=lambda b: b.get("models", 0)):
        n, m = bp.get("choices"), bp.get("models", 0)
        parts.append(f"{n}" if not m else f"{n} at {m}+ models")
    return "max " + ", ".join(parts)


@lru_cache(maxsize=2048)
def wargear_options(faction_id: str, unit_id: str) -> dict:
    """{"models": [...], "choices": [...], "limits": [...]}; empty lists if unknown."""
    empty = {"models": [], "choices": [], "limits": []}
    try:
        ds = dataset()
        view = ds.units.get_in_faction(unit_id, faction_id) or ds.units.get_in_faction(unit_id, unit_faction(faction_id))
        comp = ds.unit_composition_of(view.raw) if view is not None else None
    except Exception:
        return empty
    if not comp:
        return empty
    names = _weapon_names(unit_id)
    models = comp.get("models") or []
    multi = len(models) > 1
    out = {
        "models": [f"{m['min']}–{m['max']} {m['name']}" if m["min"] != m["max"] else f"{m['min']} {m['name']}"
                   for m in models if isinstance(m, dict)],
        "choices": [],
        "limits": [],
    }
    loadout = comp.get("loadout") or {}
    for slot in loadout.get("slots") or []:
        choices = slot.get("choices") or []
        if len(choices) < 2:
            continue  # fixed wargear, nothing to choose
        options = [_choice(c, names, unit_id) for c in choices]
        prefix = f"{slot.get('model')}: " if multi or slot.get("model") else ""
        # "nothing or Plasmacyte" reads better as an optional extra
        if options[0] == "nothing" and len(options) == 2:
            out["choices"].append(f"{prefix}optional {options[1]}")
        else:
            out["choices"].append(prefix + " / ".join(options))
    for limit in loadout.get("limits") or []:
        what = " / ".join(_choice(c, names, unit_id) for c in limit.get("choices") or [])
        if what and limit.get("breakpoints"):
            out["limits"].append(f"{what}: {_caps(limit['breakpoints'])}")
    return out


def options_line(faction_id: str, unit_id: str) -> str:
    """Compact text for the model's candidate list. The limits always go in
    (that's where models go wrong); option lists only when short, since big
    armies (Space Marines) are already close to a local model's context window.
    E.g. "Options: Necron Warrior: Gauss flayer / Gauss reaper | Limits: Plasmacyte: max 1, 2 at 6+ models"."""
    o = wargear_options(faction_id, unit_id)
    parts = []
    short = [c for c in o["choices"] if len(c) <= 80]
    if short:
        parts.append("Options: " + "; ".join(short))
    if o["limits"]:
        parts.append("Limits: " + "; ".join(o["limits"]))
    return " | ".join(parts)
