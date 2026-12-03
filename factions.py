"""Factions, Space Marine chapters and the player's own armies.

wh40kdc models a chapter (Blood Angels, Space Wolves, ...) as its own faction
with Adeptus Astartes as parent: the chapter has its own detachment list (the
generic ones plus its own), but every unit lives under Adeptus Astartes, with
chapter-only units marked (restricted_to = "Blood Angels"). The rules engine
validates a list under the chapter's id.

Players can add their own armies based on any faction or chapter, e.g. a
successor chapter "Flesh Tearers" on Blood Angels, or a second Necron army.
An own army plays with its base's units, detachments and rules but keeps its
own collection (and, if saved, its own meta briefing). Own armies are stored
in inventory.json under "custom_factions": {id: {"name": ..., "base": ...}}.

Armies of other games (Horus Heresy, Kill Team, ...) are own armies without a
base: {"name": ..., "game": pack id, "game_faction": faction id}. The app has
no rules data for them; their units come from a game pack the player keeps
(or got from someone), see game_packs.py.

Three ids matter for any faction:
- the faction id itself: collection (inventory) and meta briefing
- rules_faction(): detachments, enhancements, the rules engine (base for own armies)
- unit_faction(): where its units live in the data (Adeptus Astartes for chapters)
"""
import os
import re
from functools import lru_cache

CUSTOM_PREFIX = "custom-"


@lru_cache(maxsize=1)
def dataset():
    from wh40kdc import Dataset
    return Dataset.embedded()


@lru_cache(maxsize=1)
def _factions() -> dict[str, dict]:
    try:
        return {f.id: {"name": f.name, "parent": (f.raw or {}).get("parent_faction_id")}
                for f in dataset().factions}
    except Exception:  # names and chapters are a bonus; plain factions still work
        return {}


_custom_cache: dict = {"key": None, "data": {}}


def custom_factions() -> dict[str, dict]:
    """The player's own armies, re-read only when inventory.json changes."""
    import inventory

    path = inventory.INVENTORY_PATH
    try:
        stat = os.stat(path)
        key = (str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return {}
    if _custom_cache["key"] != key:
        _custom_cache["data"] = inventory.load_inventory().get("custom_factions", {})
        _custom_cache["key"] = key
    return _custom_cache["data"]


def is_custom(faction_id: str) -> bool:
    return faction_id in custom_factions()


def game_of(faction_id: str) -> str | None:
    """The game's name for an army of another game ("Horus Heresy"), else None
    (40k). Its units come from a game pack (game_packs.py)."""
    game_id = custom_factions().get(faction_id, {}).get("game")
    if not game_id:
        return None
    import inventory
    pack = inventory.load_inventory().get("games", {}).get(game_id)
    return pack["game"]["name"] if pack else game_id


def base_of(faction_id: str) -> str | None:
    """The faction or chapter an own army is based on, else None."""
    return custom_factions().get(faction_id, {}).get("base")


@lru_cache(maxsize=1)
def wargear_names() -> dict[str, str]:
    """Names of non-weapon wargear ("nullstone-field-generator-aura" ->
    "Nullstone Field Generator (Aura)"); weapons are in the weapons table."""
    try:
        return {w["id"]: w["name"] for w in dataset().wargear if w.get("name")}
    except Exception:
        return {}


# The GW app's sections, in its order (attached units come first only in its export).
SECTION_ORDER = ["ATTACHED UNITS", "CHARACTERS", "BATTLELINE", "DEDICATED TRANSPORTS",
                 "FORTIFICATIONS", "OTHER DATASHEETS"]


def section_of(keywords: str) -> str:
    """The app's section for a unit, from its keywords (Epic Heroes are characters)."""
    kws = {k.strip().lower() for k in (keywords or "").split(",")}
    if "character" in kws:
        return "CHARACTERS"
    if "battleline" in kws:
        return "BATTLELINE"
    if "dedicated transport" in kws:
        return "DEDICATED TRANSPORTS"
    if "fortification" in kws:
        return "FORTIFICATIONS"
    return "OTHER DATASHEETS"


def name_of(faction_id: str) -> str:
    custom = custom_factions().get(faction_id)
    if custom:
        return custom["name"]
    return _factions().get(faction_id, {}).get("name") or faction_id


def parent_of(faction_id: str) -> str | None:
    """The parent faction of a chapter ("blood-angels" -> "adeptus-astartes"), else None."""
    return _factions().get(faction_id, {}).get("parent")


def rules_faction(faction_id: str) -> str:
    """Whose detachments and rules apply: the base for own armies."""
    return base_of(faction_id) or faction_id


def unit_faction(faction_id: str) -> str:
    """Where a faction's units live in the data: Adeptus Astartes for chapters."""
    rules = rules_faction(faction_id)
    return parent_of(rules) or rules


def group_of(faction_id: str) -> str:
    """The top-level faction it is listed under ("blood-angels" -> "adeptus-astartes")."""
    return unit_faction(faction_id)


def chapters_of(faction_id: str) -> list[str]:
    return sorted((fid for fid, f in _factions().items() if f["parent"] == faction_id), key=name_of)


def allows_unit(faction_id: str, restricted_to: str) -> bool:
    """Chapter-only units are open to that chapter (and armies based on it) only."""
    if not restricted_to:
        return True
    rules = rules_faction(faction_id)
    return parent_of(rules) is not None and restricted_to == name_of(rules)


def is_chapter_army(faction_id: str) -> bool:
    """A chapter, or an own army based on one."""
    return parent_of(rules_faction(faction_id)) is not None


def label(faction_id: str) -> str:
    """"Flesh Tearers (Blood Angels)" for own armies, "Sons of Horus (Horus
    Heresy)" for armies of other games, else the plain name."""
    game = game_of(faction_id)
    if game:
        return f"{name_of(faction_id)} ({game})"
    base = base_of(faction_id)
    return f"{name_of(faction_id)} ({name_of(base)})" if base else name_of(faction_id)


def new_custom_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "army"
    taken = set(custom_factions()) | set(_factions())
    candidate, n = f"{CUSTOM_PREFIX}{slug}", 2
    while candidate in taken:
        candidate, n = f"{CUSTOM_PREFIX}{slug}-{n}", n + 1
    return candidate


def known_base(faction_id: str) -> bool:
    """Own armies can be based on any real faction or chapter (not on another own army)."""
    return faction_id in _factions()
