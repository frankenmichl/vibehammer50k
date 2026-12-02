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
        found = wargear_names()[weapon_id]
        return found[:1].upper() + found[1:]  # some entries are all lower case ("shadowloom")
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


# --- Choosing wargear (the editor) ------------------------------------------------
# wh40kdc's loadout model knows, per squad size, how many of each item a legal
# loadout can carry (bounds), fills explicit choices up to a full legal loadout
# with the split per model (complete), and explains impossible ones.

def _loadout(faction_id: str, unit_id: str):
    ds = dataset()
    view = ds.units.get_in_faction(unit_id, faction_id) or ds.units.get_in_faction(unit_id, unit_faction(faction_id))
    return ds.loadout_of(view.raw) if view is not None else None


def wargear_bounds(faction_id: str, unit_id: str, models: int) -> dict:
    """{"items": [{id, name, min, max, base}], "choosable": bool} for a squad size."""
    lo = _loadout(faction_id, unit_id)
    bounds = (lo.bounds(models) if lo else None) or {}
    base = (lo.base(models) if lo else None) or {}
    names = _weapon_names(unit_id)
    items = [{"id": wid, "name": _pretty(wid, names, unit_id), "min": b["min"], "max": b["max"],
              "base": base.get(wid, 0)} for wid, b in bounds.items()]
    items.sort(key=lambda i: (i["min"] == i["max"], i["name"].casefold()))   # choices first
    # Whole-unit choices ("all Immortals take gauss blasters or all tesla carbines"):
    # one switch instead of steppers; picking an option sets its items to the most
    # the unit can carry and the alternatives to 0.
    uniform = []
    try:
        ds = dataset()
        view = ds.units.get_in_faction(unit_id, faction_id) or ds.units.get_in_faction(unit_id, unit_faction(faction_id))
        groups = ((ds.unit_composition_of(view.raw) or {}).get("loadout") or {}).get("uniform") or [] if view else []
    except Exception:
        groups = []
    for g in groups:
        options = []
        for ch in g.get("choices") or []:
            ids = [it["id"] for it in ch.get("items") or [] if it["id"] in bounds]
            if ids:
                options.append({"label": " + ".join(_pretty(i, names, unit_id) for i in ids),
                                "set": {i: bounds[i]["max"] for i in ids}})
        if len(options) > 1:
            every = {i for o in options for i in o["set"]}
            for o in options:
                o["set"] = {i: o["set"].get(i, 0) for i in sorted(every)}
            uniform.append({"model": g.get("model") or "", "options": options})
    return {"items": items, "uniform": uniform,
            "choosable": any(i["min"] != i["max"] for i in items) or bool(uniform)}


def complete_wargear(faction_id: str, unit_id: str, models: int, choices: dict) -> tuple[dict | None, list[str]]:
    """Explicit choices ({"plasmacyte": 2}) -> the full legal loadout, or (None, reasons)."""
    lo = _loadout(faction_id, unit_id)
    if lo is None:
        return None, ["no wargear data for this unit"]
    names = _weapon_names(unit_id)
    name = lambda wid: _pretty(wid, names, unit_id)  # noqa: E731
    done = lo.complete(models, choices)
    if not done:
        bounds = lo.bounds(models) or {}
        reasons = []
        for wid, n in choices.items():
            b = bounds.get(wid)
            if b is None:
                reasons.append(f"{name(wid)} isn't an option for this unit")
            elif n > b["max"]:
                reasons.append(f"at most {b['max']} × {name(wid)} with {models} models")
            elif n < b["min"]:
                reasons.append(f"at least {b['min']} × {name(wid)} with {models} models")
        return None, reasons or ["this combination isn't possible"]
    counts = {wid: n for wid, n in done["counts"].items() if n}
    groups = [{"model": g["model_name"], "count": g["count"],
               "weapons": [{"id": w["id"], "name": name(w["id"]), "count": w["count"]} for w in g["weapons"]]}
              for g in done.get("groups") or []]
    summary = ", ".join(f"{n}x {name(wid)}" for wid, n in sorted(counts.items(), key=lambda kv: name(kv[0]).casefold()))
    return {"choices": choices, "counts": counts, "groups": groups, "summary": summary}, []
