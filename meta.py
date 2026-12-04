import config
from config import META_PATH
from storage import json_lock, read_json, write_json_atomic


def _editing_shipped_file() -> bool:
    """Running from source without a data directory: edits go straight into the
    shipped meta_guides.json (as before)."""
    return META_PATH == config.DEFAULT_META_PATH


def load_meta_guides() -> dict:
    """The shipped meta briefing with the player's own edits on top. The player's
    file only holds the factions they edited, so updates to the shipped
    briefing still reach every other faction."""
    with json_lock:
        shipped = read_json(config.DEFAULT_META_PATH, {})
        if _editing_shipped_file():
            return shipped
        return {**shipped, **read_json(META_PATH, {})}


def meta_source(faction_id: str) -> str | None:
    """Whose briefing applies to this army: its own, its base's (own armies), or
    Adeptus Astartes' (chapters without one of their own)."""
    from factions import parent_of, rules_faction

    guides = load_meta_guides()
    for candidate in (faction_id, rules_faction(faction_id), parent_of(rules_faction(faction_id))):
        if candidate in guides:
            return candidate
    return None


def own_briefing(faction_id: str) -> dict:
    """This army's own briefing only (not an inherited one), or {}."""
    return dict(load_meta_guides().get(faction_id) or {})


def get_faction_meta(faction_id: str) -> dict:
    """A faction's meta briefing; an own army without its own falls back to its
    base, a Space Marine chapter to the Adeptus Astartes one."""
    from factions import parent_of, rules_faction

    guides = load_meta_guides()
    # Own armies fall back to their base, chapters to Adeptus Astartes.
    for candidate in (faction_id, rules_faction(faction_id), parent_of(rules_faction(faction_id))):
        if candidate in guides:
            faction_id = candidate
            break
    return guides.get(
        faction_id,
        {
            "preferred_detachments": [],
            "core_combos": [],
            "avoid_units": [],
        },
    )


def save_faction_meta(faction_id: str, meta_data: dict) -> None:
    from backup import snapshot_before_write

    with json_lock:
        if _editing_shipped_file():
            guides = read_json(META_PATH, {})
        else:
            guides = read_json(META_PATH, {}) if META_PATH.exists() else {}
        guides[faction_id] = meta_data
        snapshot_before_write("meta")
        write_json_atomic(META_PATH, guides)


# --- Meta packs: the briefing as a file, to update and share ------------------------
# A meta briefing per faction, version 2 (all new fields optional; the text lines
# of version 1 keep working):
#
#   {"preferred_detachments": ["Cursed Legion + Skyshroud Spearhead (3 DP)"],
#    "core_combos": ["Lokhust Lord can lead Lokhust Destroyers"],
#    "avoid_units": [],
#    "units": [{"name": "Nekrosor Ammentar", "share": 0.62}],          # share of lists
#    "detachments": [{"name": "Cursed Legion + Skyshroud Spearhead", "dp": 3, "share": 0.35,
#                     "win_rate": 0.54, "staples": ["Lokhust Destroyers", "Lokhust Lord"]}],
#    "standing": {"rank": 21, "of": 28, "win_rate": 0.468, "games": 917},
#    "updated": "2026-11-22"}                                           # end of the data window
#
# A pack: {"format": "vibehammer-meta-pack", "version": 1,
#          "about": {"source", "window", "updated", "author"}, "factions": {id: briefing}}
# Statistics only: names, shares, ranks, dates. No rules texts.
import re as _re

META_FORMAT = "vibehammer-meta-pack"
META_VERSION = 1
_MAX_TEXT = 500       # one line (a top-10 unit list is ~330 characters), never a whole rules text
_MAX_ITEMS = 40


class MetaPackError(ValueError):
    pass


def _line(value, what: str) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > _MAX_TEXT:
        raise MetaPackError(f"{what} is longer than {_MAX_TEXT} characters (a pack holds statistics, not texts).")
    return text


def _share(value, what: str) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise MetaPackError(f"{what} must be a number between 0 and 1.") from None
    if not 0 <= number <= 1:
        raise MetaPackError(f"{what} must be between 0 and 1 (e.g. 0.35 for 35%).")
    return round(number, 4)


def _date(value, what: str) -> str | None:
    if not value:
        return None
    if not _re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value)):
        raise MetaPackError(f"{what} must be a date like 2026-11-22.")
    return str(value)


def clean_briefing(raw: dict, faction: str) -> dict:
    """One faction's briefing, checked and reduced to the known fields."""
    if not isinstance(raw, dict):
        raise MetaPackError(f"{faction}: not a briefing.")
    lines = lambda key: [t for t in (_line(x, f"{faction}: {key}") for x in (raw.get(key) or [])[:_MAX_ITEMS]) if t]  # noqa: E731
    out = {"preferred_detachments": lines("preferred_detachments"), "core_combos": lines("core_combos"),
           "avoid_units": lines("avoid_units")}
    units = []
    for u in (raw.get("units") or [])[:_MAX_ITEMS]:
        if isinstance(u, dict) and _line(u.get("name"), f"{faction}: a unit"):
            units.append({"name": _line(u["name"], f"{faction}: a unit"), "share": _share(u.get("share"), f"{faction}: share")})
    if units:
        out["units"] = units
    dets = []
    for d in (raw.get("detachments") or [])[:_MAX_ITEMS]:
        if not isinstance(d, dict) or not _line(d.get("name"), f"{faction}: a detachment"):
            continue
        entry = {"name": _line(d["name"], f"{faction}: a detachment"),
                 "share": _share(d.get("share"), f"{faction}: detachment share"),
                 "win_rate": _share(d.get("win_rate"), f"{faction}: win rate"),
                 "staples": [t for t in (_line(x, f"{faction}: a staple") for x in (d.get("staples") or [])[:15]) if t]}
        if isinstance(d.get("dp"), int) and 0 < d["dp"] <= 10:
            entry["dp"] = d["dp"]
        dets.append(entry)
    if dets:
        out["detachments"] = dets
    st = raw.get("standing")
    if isinstance(st, dict):
        out["standing"] = {k: v for k, v in {
            "rank": st.get("rank") if isinstance(st.get("rank"), int) else None,
            "of": st.get("of") if isinstance(st.get("of"), int) else None,
            "win_rate": _share(st.get("win_rate"), f"{faction}: win rate"),
            "games": st.get("games") if isinstance(st.get("games"), int) else None}.items() if v is not None}
    updated = _date(raw.get("updated"), f"{faction}: updated")
    if updated:
        out["updated"] = updated
    return out


def clean_meta_pack(raw: dict) -> dict:
    if not isinstance(raw, dict) or raw.get("format") != META_FORMAT:
        raise MetaPackError("That is not a Vibehammer meta pack.")
    if not isinstance(raw.get("version"), int) or raw["version"] > META_VERSION:
        raise MetaPackError("That pack was made with a newer version of the app; update the app first.")
    about = raw.get("about") if isinstance(raw.get("about"), dict) else {}
    factions = raw.get("factions") if isinstance(raw.get("factions"), dict) else {}
    if not factions:
        raise MetaPackError("The pack has no factions.")
    return {"format": META_FORMAT, "version": META_VERSION,
            "about": {"source": _line(about.get("source"), "The source"), "window": _line(about.get("window"), "The window"),
                      "updated": _date(about.get("updated"), "The date"), "author": _line(about.get("author"), "The author")},
            "factions": {_line(f, "A faction id")[:80]: clean_briefing(b, f) for f, b in list(factions.items())[:200]}}


def export_meta_pack() -> dict:
    guides = load_meta_guides()
    about = guides.get("_about", {})
    return {"format": META_FORMAT, "version": META_VERSION,
            "about": {"source": about.get("source") or "", "window": about.get("window") or "",
                      "updated": about.get("updated"), "author": about.get("author") or ""},
            "factions": {f: b for f, b in guides.items() if not f.startswith("_")}}


def import_meta_pack(pack: dict) -> dict:
    """Install a (checked) pack as the player's briefing for its factions; other
    factions keep theirs. Returns {"factions": n, "about": ...}."""
    from backup import snapshot_before_write
    with json_lock:
        guides = read_json(META_PATH, {}) if META_PATH.exists() else {}
        guides.update(pack["factions"])
        guides["_about"] = {k: v for k, v in pack["about"].items() if v}
        snapshot_before_write("meta")
        write_json_atomic(META_PATH, guides)
    return {"factions": len(pack["factions"]), "about": guides["_about"]}


def meta_updated(faction_id: str | None = None) -> str | None:
    """End date of the briefing's data (per faction if it has one, else overall)."""
    guides = load_meta_guides()
    if faction_id and guides.get(faction_id, {}).get("updated"):
        return guides[faction_id]["updated"]
    return guides.get("_about", {}).get("updated")
