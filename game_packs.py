"""Game packs (a preview: the format may still change; bump VERSION and keep
importing older versions when it does): the player's own data for games the app has no rules data for
(Horus Heresy, Kill Team, The Old World...), to share with others as a file.

A pack holds what inventory and list building need, and nothing else: names
of factions, units and wargear, sections (HQ, Troops...), squad sizes and
points. No datasheets, profiles, abilities or rules texts, and no free-text
fields where they could be pasted: every field is a short name, a number or a
flag (see AGENTS.md, "Rules data and other people's content").

Packs live in inventory.json under "games" (so backups and snapshots include
them); a player's army of such a game is an own army with {"game": pack id,
"game_faction": faction id}, its counts kept like any other army's.

File format (export/import), version 2 (version 1 packs still import):

    {"format": "vibehammer-game-pack", "version": 2,
     "game": {"id": "horus-heresy", "name": "Horus Heresy", "edition": "3rd",
              "author": "", "updated": "2026-12-03"},
     "sections": ["HQ", "Troops", "Elites"],
     "organisations": [{"id": "crusade", "name": "Crusade Force Organisation",
                        "slots": [{"section": "HQ", "min": 1, "max": 2},
                                  {"section": "Troops", "min": 2, "max": 6}]}],
     "factions": [{"id": "legiones-astartes", "name": "Legiones Astartes",
                   "units": [{"id": "legion-tactical-squad", "name": "Legion Tactical Squad",
                              "section": "Troops", "character": false, "max_per_list": 0,
                              "sizes": [{"min": 10, "max": 20, "points": 100, "per_model": 10}],
                              "wargear": [{"id": "volkite-charger", "name": "Volkite charger",
                                           "points": 5, "max": 1, "per_models": 5}]}]}]}

Wargear: an option a unit may take, at points each, at most `max` per unit,
or `max` per `per_models` models ("1 per 5 models") when per_models is set;
max 0 means no limit beyond one per model. max_per_list 0: no limit on copies.
An organisation chart sets min/max units per section for a list.
"""
import re
from datetime import date

FORMAT = "vibehammer-game-pack"
VERSION = 2
MAX_NAME = 80
MAX_FACTIONS = 100
MAX_UNITS = 1000          # per faction
MAX_SECTIONS = 30
MAX_SIZES = 10
MAX_WARGEAR = 60          # per unit
MAX_ORGANISATIONS = 20
MAX_MODELS = 1000
MAX_POINTS = 100_000


class PackError(ValueError):
    """A pack that can't be used, with a reason for the player."""


def slug(text: str, taken: set[str] = frozenset()) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-") or "item"
    candidate, n = base, 2
    while candidate in taken:
        candidate, n = f"{base}-{n}", n + 1
    return candidate


def _name(value, what: str, required: bool = True) -> str:
    text = " ".join(str(value or "").split())     # one line, no tabs or newlines
    if required and not text:
        raise PackError(f"{what} needs a name.")
    if len(text) > MAX_NAME:
        raise PackError(f"{what} '{text[:30]}…' is longer than {MAX_NAME} characters.")
    return text


def _int(value, what: str, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise PackError(f"{what} must be a whole number.") from None
    if not low <= number <= high:
        raise PackError(f"{what} must be between {low} and {high}.")
    return number


def _sizes(raw, unit: str) -> list[dict]:
    sizes = []
    for s in (raw or [])[:MAX_SIZES]:
        if not isinstance(s, dict):
            raise PackError(f"{unit}: a squad size is not valid.")
        low = _int(s.get("min", 1), f"{unit}: fewest models", 1, MAX_MODELS)
        high = _int(s.get("max", low), f"{unit}: most models", low, MAX_MODELS)
        sizes.append({"min": low, "max": high,
                      "points": _int(s.get("points", 0), f"{unit}: points", 0, MAX_POINTS),
                      "per_model": _int(s.get("per_model", 0), f"{unit}: points per extra model", 0, MAX_POINTS)})
    return sizes or [{"min": 1, "max": 1, "points": 0, "per_model": 0}]


def _wargear(raw, unit: str) -> list[dict]:
    items, ids, names = [], set(), set()
    for w in (raw or [])[:MAX_WARGEAR]:
        if not isinstance(w, dict):
            raise PackError(f"{unit}: a wargear option is not valid.")
        name = _name(w.get("name"), f"A wargear option of {unit}")
        if name.lower() in names:
            raise PackError(f"{unit} has the wargear option '{name}' twice.")
        names.add(name.lower())
        w_id = slug(w.get("id") or name, ids)
        ids.add(w_id)
        items.append({"id": w_id, "name": name,
                      "points": _int(w.get("points", 0), f"{unit}, {name}: points", 0, MAX_POINTS),
                      "max": _int(w.get("max", 0), f"{unit}, {name}: most per unit", 0, MAX_MODELS),
                      "per_models": _int(w.get("per_models", 0), f"{unit}, {name}: per how many models", 0, MAX_MODELS)})
    return items


def _organisations(raw, sections: list[str]) -> list[dict]:
    orgs, ids = [], set()
    for o in (raw or [])[:MAX_ORGANISATIONS]:
        if not isinstance(o, dict):
            raise PackError("An organisation chart is not valid.")
        name = _name(o.get("name"), "An organisation chart")
        o_id = slug(o.get("id") or name, ids)
        ids.add(o_id)
        slots, seen = [], set()
        for s in (o.get("slots") or [])[:MAX_SECTIONS]:
            if not isinstance(s, dict):
                raise PackError(f"{name}: a slot is not valid.")
            section = _name(s.get("section"), f"A slot of {name}")
            if section.lower() in seen:
                continue
            seen.add(section.lower())
            if section.lower() not in (x.lower() for x in sections):
                sections.append(section)
            low = _int(s.get("min", 0), f"{name}, {section}: fewest", 0, 100)
            slots.append({"section": section, "min": low,
                          "max": _int(s.get("max", low), f"{name}, {section}: most", low, 100)})
        orgs.append({"id": o_id, "name": name, "slots": slots})
    return orgs


def clean_pack(raw: dict) -> dict:
    """A pack from a file or the editor, checked and reduced to the known fields.
    Unknown fields are dropped, so nothing else (rules texts) travels along."""
    if not isinstance(raw, dict) or raw.get("format", FORMAT) != FORMAT:
        raise PackError("That is not a Vibehammer game pack.")
    if _int(raw.get("version", VERSION), "Pack version", 1, 10**6) > VERSION:
        raise PackError("That pack was made with a newer version of the app; update the app first.")
    game = raw.get("game") if isinstance(raw.get("game"), dict) else {}
    name = _name(game.get("name"), "The game")
    sections = []
    for s in (raw.get("sections") or [])[:MAX_SECTIONS]:
        s = _name(s, "A section")
        if s.lower() not in (x.lower() for x in sections):
            sections.append(s)
    factions, faction_ids = [], set()
    for f in (raw.get("factions") or [])[:MAX_FACTIONS]:
        if not isinstance(f, dict):
            raise PackError("A faction is not valid.")
        f_name = _name(f.get("name"), "A faction")
        f_id = slug(f.get("id") or f_name, faction_ids)
        faction_ids.add(f_id)
        units, unit_ids, unit_names = [], set(), set()
        for u in (f.get("units") or [])[:MAX_UNITS]:
            if not isinstance(u, dict):
                raise PackError(f"{f_name}: a unit is not valid.")
            u_name = _name(u.get("name"), f"A unit of {f_name}")
            if u_name.lower() in unit_names:
                raise PackError(f"{f_name} has two units called '{u_name}'.")
            unit_names.add(u_name.lower())
            u_id = slug(u.get("id") or u_name, unit_ids)
            unit_ids.add(u_id)
            section = _name(u.get("section"), f"{u_name}'s section", required=False)
            if section and section.lower() not in (x.lower() for x in sections):
                if len(sections) >= MAX_SECTIONS:
                    raise PackError(f"More than {MAX_SECTIONS} sections.")
                sections.append(section)
            units.append({"id": u_id, "name": u_name, "section": section,
                          "character": bool(u.get("character")),
                          "max_per_list": _int(u.get("max_per_list", 0), f"{u_name}: most per list", 0, 100),
                          "sizes": _sizes(u.get("sizes"), u_name), "wargear": _wargear(u.get("wargear"), u_name)})
        factions.append({"id": f_id, "name": f_name, "units": units})
    return {
        "format": FORMAT, "version": VERSION,
        "game": {"id": slug(game.get("id") or name), "name": name,
                 "edition": _name(game.get("edition"), "The edition", required=False),
                 "author": _name(game.get("author"), "The author", required=False),
                 "updated": _name(game.get("updated") or date.today().isoformat(), "The date", required=False)},
        "sections": sections,
        "organisations": _organisations(raw.get("organisations"), sections),
        "factions": factions,
    }


def new_pack(name: str) -> dict:
    return clean_pack({"game": {"name": name}, "factions": []})


def unit_points(unit: dict, models: int) -> int | None:
    """Points for a squad of this size, or None if the size isn't allowed."""
    for s in unit.get("sizes") or []:
        if s["min"] <= models <= s["max"]:
            return s["points"] + (models - s["min"]) * s["per_model"]
    return None


def points_text(unit: dict) -> str:
    """'10-20 models: 100 pts +10 per model' for the inventory."""
    parts = []
    for s in unit.get("sizes") or []:
        models = f"{s['min']}" if s["min"] == s["max"] else f"{s['min']}-{s['max']}"
        extra = f" +{s['per_model']} per model" if s["per_model"] and s["max"] > s["min"] else ""
        parts.append(f"{models} model{'s' if s['max'] > 1 else ''}: {s['points']} pts{extra}" if s["points"] else
                     f"{models} model{'s' if s['max'] > 1 else ''}")
    return "; ".join(parts)


def find_faction(pack: dict, faction_id: str) -> dict | None:
    return next((f for f in pack.get("factions", []) if f["id"] == faction_id), None)


# --- Lists for armies of other games -------------------------------------------------

def wargear_limit(item: dict, models: int) -> int:
    """How many of a wargear option a squad of this size may take."""
    if item.get("per_models"):
        return (models // item["per_models"]) * max(1, item.get("max") or 1)
    return item["max"] if item.get("max") else models


def check_list(pack: dict, faction: dict, roster: dict, points_limit: int, organisation_id: str | None) -> dict:
    """Price and check a list: squad sizes, wargear limits, copies per list,
    the organisation chart and the points limit. Returns a result like the
    40k lists' (units, total_points, valid, errors) plus the slots used."""
    by_id = {u["id"]: u for u in faction.get("units", [])}
    errors, units, total = [], [], 0
    copies: dict[str, int] = {}
    for entry in roster.get("units") or []:
        unit = by_id.get(str(entry.get("unit_id")))
        if unit is None:
            errors.append(f"Unknown unit '{entry.get('unit_id')}'.")
            continue
        try:
            models = int(entry.get("models") or unit["sizes"][0]["min"])
        except (TypeError, ValueError):
            models = unit["sizes"][0]["min"]
        points = unit_points(unit, models)
        if points is None:
            sizes = ", ".join(f"{s['min']}" if s["min"] == s["max"] else f"{s['min']}-{s['max']}" for s in unit["sizes"])
            errors.append(f"{unit['name']}: {models} models isn't a legal size ({sizes}).")
            points = 0
        chosen = []
        wanted = entry.get("wargear") if isinstance(entry.get("wargear"), dict) else {}
        for item in unit.get("wargear", []):
            try:
                count = max(0, int(wanted.get(item["id"], 0)))
            except (TypeError, ValueError):
                count = 0
            if not count:
                continue
            limit = wargear_limit(item, models)
            if count > limit:
                errors.append(f"{unit['name']}: at most {limit} × {item['name']} with {models} models.")
            chosen.append({"id": item["id"], "name": item["name"], "count": count, "points": count * item["points"]})
            points += count * item["points"]
        copies[unit["id"]] = copies.get(unit["id"], 0) + 1
        total += points
        units.append({"unit_id": unit["id"], "name": unit["name"], "section": unit.get("section") or "",
                      "models": models, "points": points, "character": unit.get("character", False),
                      "is_warlord": bool(entry.get("is_warlord")), "wargear": chosen})
    for unit_id, n in copies.items():
        cap = by_id[unit_id].get("max_per_list") or 0
        if cap and n > cap:
            errors.append(f"{by_id[unit_id]['name']}: at most {cap} per list, you have {n}.")
    slots = []
    org = next((o for o in pack.get("organisations", []) if o["id"] == organisation_id), None)
    if org:
        used: dict[str, int] = {}
        for u in units:
            used[u["section"].lower()] = used.get(u["section"].lower(), 0) + 1
        known = {s["section"].lower() for s in org["slots"]}
        for s in org["slots"]:
            n = used.get(s["section"].lower(), 0)
            slots.append({**s, "used": n})
            if n < s["min"]:
                errors.append(f"{org['name']}: at least {s['min']} {s['section']}, you have {n}.")
            elif n > s["max"]:
                errors.append(f"{org['name']}: at most {s['max']} {s['section']}, you have {n}.")
        for section, n in used.items():
            if section not in known:
                name = next(u["section"] for u in units if u["section"].lower() == section) or "(no section)"
                errors.append(f"{org['name']} has no slot for {name} ({n} unit{'s' if n > 1 else ''}).")
    warlords = sum(u["is_warlord"] for u in units)
    if warlords > 1:
        errors.append("Only one Warlord.")
    if any(not u["character"] for u in units if u["is_warlord"]):
        errors.append("The Warlord must be a character.")
    if points_limit and total > points_limit:
        errors.append(f"{total} / {points_limit} pts: {total - points_limit} over the limit.")
    return {"game": pack["game"]["id"], "game_name": pack["game"]["name"], "faction": faction["id"],
            "organisation": org["id"] if org else None, "organisation_name": org["name"] if org else None,
            "slots": slots, "units": units, "total_points": total, "points_limit": points_limit,
            "valid": not errors, "errors": errors}


def list_text(result: dict, army_name: str) -> str:
    """A list as plain text, for a message or a printout."""
    lines = [f"{army_name} ({result['game_name']}) – {result['total_points']}"
             + (f" / {result['points_limit']}" if result.get("points_limit") else "") + " pts"]
    if result.get("organisation_name"):
        lines.append(result["organisation_name"])
    section = None
    for u in sorted(result["units"], key=lambda u: (_section_order(result, u["section"]), u["name"].lower())):
        if u["section"] != section:
            section = u["section"]
            lines += ["", (section or "Units").upper()]
        gear = ", ".join(f"{w['count']}x {w['name']}" for w in u["wargear"])
        lines.append(f"- {u['models']}x {u['name']}{' [Warlord]' if u['is_warlord'] else ''}"
                     f"{f' ({gear})' if gear else ''}: {u['points']} pts")
    return "\n".join(lines) + "\n"


def _section_order(result: dict, section: str) -> int:
    order = [s["section"].lower() for s in result.get("slots") or []]
    return order.index(section.lower()) if section.lower() in order else len(order)
