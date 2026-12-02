"""Read army lists other people share: pasted text or a file.

wh40kdc detects the format itself: the GW app's text export, New Recruit
(JSON and its text formats), ListForge, Rosterizer and more. The converters
carry names, points and structure, never rules text. Text that is no known
format (a chatty message) is not an error: the caller can hand it to the
model as it is.

There is no export to New Recruit: its import needs New Recruit's internal ids
for every unit and option (a roster with names only loads empty or with errors).
"""
import json
import re
from functools import lru_cache
from pathlib import Path

from factions import dataset

FORMAT_NAMES = {
    "gw": "GW app", "gw-headerless": "GW app",
    "newrecruit-json": "New Recruit", "newrecruit-simple": "New Recruit",
    "newrecruit-wtc-compact": "New Recruit (WTC)", "newrecruit-wtc-full": "New Recruit (WTC)",
    "listforge": "ListForge", "listforge-text": "ListForge",
    "rosterizer": "Rosterizer", "roster-json": "roster JSON", "battlescribe": "BattleScribe",
}


# Exports of the GW app in other languages use the same layout with translated
# labels (unit and wargear names stay English). wh40kdc reads the English one,
# so the labels are translated first, using the language packs in
# gw_languages.json. Terms a pack doesn't know are reported as problems.
_LANGUAGES_PATH = Path(__file__).resolve().parent / "gw_languages.json"
_ENGLISH_SECTIONS = {"CHARACTERS", "BATTLELINE", "DEDICATED TRANSPORTS", "OTHER DATASHEETS", "ALLIED UNITS",
                     "FORTIFICATIONS", "ATTACHED UNITS"}
_CAPS_LINE = re.compile(r"^[A-ZÄÖÜÀ-Þ][A-ZÄÖÜÀ-Þ0-9 \-/&']+$")


@lru_cache(maxsize=1)
def _languages() -> dict:
    data = json.loads(_LANGUAGES_PATH.read_text(encoding="utf-8"))
    return {code: pack for code, pack in data.items() if not code.startswith("_")}


def _detect_language(text: str) -> tuple[str | None, dict | None]:
    for code, pack in _languages().items():
        if any(re.search(rf"\b{re.escape(m)}\b", text) for m in pack.get("markers", [])):
            return code, pack
    return None, None


def _join_wrapped(lines: list[str]) -> list[str]:
    """The app wraps long header lines after a hyphen: "Sonnenfinsternis-" / "Speerspitze (...)"."""
    out: list[str] = []
    for line in lines:
        if out and out[-1].rstrip().endswith("-") and line.strip() and not out[-1].lstrip().startswith(("•", "◦")):
            out[-1] = out[-1].rstrip() + line.strip()
        else:
            out.append(line)
    return out


def translate_gw(text: str) -> tuple[str, str | None, list[dict]]:
    """A GW app export in another language -> (English layout, language code, unknown terms)."""
    code, pack = _detect_language(text)
    if pack is None:
        # No language pack: still report section headings that aren't English,
        # which is how an app export in a new language shows up.
        unknown = [{"kind": "section", "text": line.strip()} for line in text.splitlines()
                   if _CAPS_LINE.match(line.strip()) and line.strip() not in _ENGLISH_SECTIONS
                   and len(line.strip()) > 3]
        return text, None, unknown
    word = re.escape(pack["points"])
    out, unknown, skipping_errors = [], [], False
    seen_title, seen_section = False, False
    for line in _join_wrapped(text.splitlines()):
        stripped = line.strip()
        is_title = bool(stripped) and not seen_title
        seen_title = seen_title or bool(stripped)
        # The app's own validation messages are not part of the list.
        if stripped == pack.get("errors_header"):
            skipping_errors = True
            continue
        if skipping_errors:
            if not stripped or stripped.startswith("•"):
                continue
            skipping_errors = False
        if stripped in pack.get("sections", {}):
            seen_section = True
            out.append(pack["sections"][stripped])
            continue
        m = re.match(rf"^{re.escape(pack.get('attached_unit', '-'))}\s+(\d+)$", stripped)
        if m:
            out.append(f"Attached Unit {m.group(1)}")
            continue
        if stripped in pack.get("dispositions", {}):
            out.append(pack["dispositions"][stripped])
            continue
        m = re.match(rf"^(\s*)(\S.*?)\s*\(([\d.,]+)\s*{word}\)\s*$", line)
        if m and m.group(2) in pack.get("battle_sizes", {}):
            out.append(f"{m.group(1)}{pack['battle_sizes'][m.group(2)]} ({m.group(3)} Points)")
            continue
        if m and not seen_section and not is_title:
            # A points line in the header that isn't the title: an unknown battle size.
            unknown.append({"kind": "battle size", "text": m.group(2)})
        # "A und B (3 Kontingentspunkte)": one detachment per line.
        m = re.match(rf"^(.*?)\s*\((\d+)\s*{re.escape(pack['detachment_points'])}\)\s*$", stripped)
        if m:
            names = [pack.get("detachments", {}).get(n.strip(), n.strip())
                     for n in m.group(1).split(f" {pack.get('and', 'and')} ")]
            out.extend(names[:-1])
            out.append(f"{names[-1]} ({m.group(2)} Detachment Points)")
            continue
        m = re.match(rf"^(\s*•\s*){re.escape(pack.get('attached_as', '-'))}:\s*(\w+)(?:\s*\((\w+)\))?\s*$", line)
        if m:
            roles = pack.get("roles", {})
            if m.group(2) not in roles:
                unknown.append({"kind": "attachment role", "text": m.group(2)})
            kind = f" ({roles.get(m.group(3), m.group(3))})" if m.group(3) else ""
            out.append(f"{m.group(1)}Attached as: {roles.get(m.group(2), m.group(2))}{kind}")
            continue
        if _CAPS_LINE.match(stripped) and stripped not in _ENGLISH_SECTIONS:
            seen_section = True
            unknown.append({"kind": "section", "text": stripped})
        line = re.sub(rf"\b{word}\b", "pts", line)
        line = line.replace(pack.get("exported_with", "\0"), "Exported with App Version")
        if pack.get("warlord"):
            line = re.sub(rf"^(\s*[•◦]\s*){re.escape(pack['warlord'])}\s*$", r"\1Warlord", line)
        out.append(line)
    return "\n".join(out), code, unknown


def from_german_gw(text: str) -> str:
    """Kept for callers of the first version: translation from any known language."""
    return translate_gw(text)[0]


def looks_like_a_list(text: str) -> bool:
    """Bullets or several "Name (N points)" lines: worth reporting if unreadable."""
    return "•" in text or len(re.findall(r"\(\s*[\d.,]+\s*\w+\s*\)\s*$", text, re.MULTILINE)) >= 3


def import_list(text: str) -> dict:
    """Recognise a shared list. Returns {"recognized": False} for unknown text."""
    from wh40kdc.imports import try_import_roster

    normalized, language, unknown = translate_gw(text or "")
    result = try_import_roster(normalized, dataset())
    if not result.get("ok"):
        problems = [{"kind": "format", "text": result.get("message") or "not recognised"}] \
            if looks_like_a_list(text or "") else []
        return {"recognized": False, "reason": result.get("reason"), "message": result.get("message"),
                "language": language, "problems": problems}
    roster = result["roster"]
    # wh40kdc names the first character Warlord when a list has none; for a
    # shared list that would be a guess shown as fact.
    warlord_given = result.get("format") not in ("gw", "gw-headerless") or \
        re.search(r"\bwarlord\b", normalized, re.IGNORECASE) is not None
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
            "is_warlord": bool(u.get("is_warlord")) and warlord_given,
            "enhancement": enh.get("raw_name") if enh else None,
            "leads": (lead.get("bodyguard_ref") or {}).get("raw_name"),
            "leads_guessed": bool(lead.get("provisional")),
            "wargear": [w["ref"]["raw_name"] for w in u.get("wargear") or []],
            # Counts per wargear id, usable as the editor's wargear choices.
            "wargear_counts": {w["ref"]["id"]: w.get("count", 1) for w in u.get("wargear") or []
                               if w["ref"].get("resolved") and w["ref"].get("id")},
        })
    points = roster.get("points") or {}
    return {
        "recognized": True,
        "format": FORMAT_NAMES.get(result.get("format"), result.get("format")),
        "name": roster.get("name") or "",
        "faction_id": roster.get("faction_id"),
        "detachments": [d["ref"]["raw_name"] for d in roster.get("detachments") or []],
        "unresolved_detachments": [d["ref"]["raw_name"] for d in roster.get("detachments") or []
                                   if not d["ref"].get("resolved")],
        "battle_size": roster.get("battle_size"),
        "force_disposition": roster.get("force_disposition"),
        # What the list itself says, else what its units add up to.
        "points": points.get("total_reported") or points.get("total_computed"),
        "points_limit": points.get("declared_limit"),
        "units": units,
        "unresolved": [u["name"] for u in units if not u["unit_id"]],
        "warlord_given": warlord_given,
        "language": language,
        # Everything not understood, for the import-problem log.
        "problems": unknown
        + [{"kind": "detachment or disposition", "text": d["ref"]["raw_name"]}
           for d in roster.get("detachments") or [] if not d["ref"].get("resolved")]
        + [{"kind": "unit", "text": u["name"]} for u in units if not u["unit_id"]],
    }


def from_newrecruit(text: str) -> dict:
    """A New Recruit JSON export (kept for the file upload of earlier versions)."""
    import json

    try:
        json.loads(text)
    except ValueError as e:
        raise ValueError("That is not a New Recruit JSON export (export the list as \"json\" in New Recruit).") from e
    parsed = import_list(text)
    if not parsed["recognized"]:
        raise ValueError(parsed.get("message") or "The list could not be read.")
    return parsed


def describe_list(parsed: dict) -> str:
    """A compact text version, e.g. for the opponent notes in the prompt."""
    lines = [f"{parsed.get('name') or 'Army list'}: {parsed.get('faction_id')}, "
             f"{' + '.join(parsed.get('detachments') or [])}, {parsed.get('points')} pts"
             + ("" if parsed.get("warlord_given", True) else " (no Warlord chosen in the list)")]
    for u in parsed.get("units") or []:
        extra = []
        if u.get("is_warlord"):
            extra.append("Warlord")
        if u.get("enhancement"):
            extra.append(u["enhancement"])
        if u.get("leads"):
            extra.append(f"{'probably leads' if u.get('leads_guessed') else 'leads'} {u['leads']}")
        lines.append(f"- {u['models']}x {u['name']}" + (f" ({', '.join(extra)})" if extra else ""))
    return "\n".join(lines)
