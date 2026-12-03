"""Game packs: the player's own data for games the app has no rules data for
(Horus Heresy, Kill Team, The Old World...), to share with others as a file.

A pack holds what inventory and list building need, and nothing else: names
of factions, units and wargear, sections (HQ, Troops...), squad sizes and
points. No datasheets, profiles, abilities or rules texts, and no free-text
fields where they could be pasted: every field is a short name, a number or a
flag (see AGENTS.md, "Rules data and other people's content").

Packs live in inventory.json under "games" (so backups and snapshots include
them); a player's army of such a game is an own army with {"game": pack id,
"game_faction": faction id}, its counts kept like any other army's.

File format (export/import), version 1:

    {"format": "vibehammer-game-pack", "version": 1,
     "game": {"id": "horus-heresy", "name": "Horus Heresy", "edition": "3rd",
              "author": "", "updated": "2026-12-03"},
     "sections": ["HQ", "Troops", "Elites"],
     "factions": [{"id": "legiones-astartes", "name": "Legiones Astartes",
                   "units": [{"id": "legion-tactical-squad", "name": "Legion Tactical Squad",
                              "section": "Troops", "character": false,
                              "sizes": [{"min": 10, "max": 20, "points": 100, "per_model": 10}]}]}]}
"""
import re
from datetime import date

FORMAT = "vibehammer-game-pack"
VERSION = 1
MAX_NAME = 80
MAX_FACTIONS = 100
MAX_UNITS = 1000          # per faction
MAX_SECTIONS = 30
MAX_SIZES = 10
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
                          "character": bool(u.get("character")), "sizes": _sizes(u.get("sizes"), u_name)})
        factions.append({"id": f_id, "name": f_name, "units": units})
    return {
        "format": FORMAT, "version": VERSION,
        "game": {"id": slug(game.get("id") or name), "name": name,
                 "edition": _name(game.get("edition"), "The edition", required=False),
                 "author": _name(game.get("author"), "The author", required=False),
                 "updated": _name(game.get("updated") or date.today().isoformat(), "The date", required=False)},
        "sections": sections,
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
