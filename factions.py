"""Factions and Space Marine chapters.

wh40kdc models a chapter (Blood Angels, Space Wolves, ...) as its own faction
with Adeptus Astartes as parent: the chapter has its own detachment list (the
generic ones plus its own), but every unit lives under Adeptus Astartes, with
chapter-only units marked (restricted_to = "Blood Angels"). The rules engine
validates a list under the chapter's id. The collection and the meta briefing
are shared with the parent.
"""
from functools import lru_cache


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


def name_of(faction_id: str) -> str:
    return _factions().get(faction_id, {}).get("name") or faction_id


def parent_of(faction_id: str) -> str | None:
    """The parent faction of a chapter ("blood-angels" -> "adeptus-astartes"), else None."""
    return _factions().get(faction_id, {}).get("parent")


def unit_faction(faction_id: str) -> str:
    """Where a faction's units, collection and meta live: the parent for chapters."""
    return parent_of(faction_id) or faction_id


def chapters_of(faction_id: str) -> list[str]:
    return sorted((fid for fid, f in _factions().items() if f["parent"] == faction_id), key=name_of)


def allows_unit(faction_id: str, restricted_to: str) -> bool:
    """Chapter-only units are open to that chapter only; others to everyone."""
    return not restricted_to or (parent_of(faction_id) is not None and restricted_to == name_of(faction_id))
