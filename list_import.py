"""Read army lists other people share: pasted text or a file.

wh40kdc detects the format itself: the GW app's text export, New Recruit
(JSON and its text formats), ListForge, Rosterizer and more. The converters
carry names, points and structure, never rules text. Text that is no known
format (a chatty message) is not an error: the caller can hand it to the
model as it is.

There is no export to New Recruit: its import needs New Recruit's internal ids
for every unit and option (a roster with names only loads empty or with errors).
"""
import re

from factions import dataset

FORMAT_NAMES = {
    "gw": "GW app", "gw-headerless": "GW app",
    "newrecruit-json": "New Recruit", "newrecruit-simple": "New Recruit",
    "newrecruit-wtc-compact": "New Recruit (WTC)", "newrecruit-wtc-full": "New Recruit (WTC)",
    "listforge": "ListForge", "listforge-text": "ListForge",
    "rosterizer": "Rosterizer", "roster-json": "roster JSON", "battlescribe": "BattleScribe",
}


# The German GW app exports the same layout with German labels (unit and
# wargear names stay English). wh40kdc reads the English one, so translate the
# fixed labels first. Only labels seen in real exports or certain are listed.
_GERMAN_SECTIONS = {
    "CHARAKTERMODELLE": "CHARACTERS",
    "LINIENTRUPPEN": "BATTLELINE",
    "ANGESCHLOSSENE TRANSPORTFAHRZEUGE": "DEDICATED TRANSPORTS",
    "WEITERE DATENBLÄTTER": "OTHER DATASHEETS",
    "ALLIIERTE EINHEITEN": "ALLIED UNITS",
    "BEFESTIGUNGEN": "FORTIFICATIONS",
    "ANGESCHLOSSENE EINHEITEN": "ATTACHED UNITS",
}
_GERMAN_BATTLE_SIZES = {"Einsatzverband": "Strike Force", "Kampfpatrouille": "Combat Patrol"}
# The German app translates some detachment and Force Disposition names. Only
# names seen in real exports are listed; unknown ones show up as "not recognised".
_GERMAN_DETACHMENTS = {"Sonnenfinsternis-Speerspitze": "Skyshroud Spearhead"}
_GERMAN_DISPOSITIONS = {"Lösche den Feind aus": "Purge the Foe"}
_GERMAN_ROLES = {"Anführer": "Leader", "Unterstützung": "Support", "Leibwächter": "Bodyguard",
                 "Charaktermodell": "Character", "Linientruppen": "Battleline"}


def _join_wrapped(lines: list[str]) -> list[str]:
    """The app wraps long header lines after a hyphen: "Sonnenfinsternis-" / "Speerspitze (...)"."""
    out: list[str] = []
    for line in lines:
        if out and out[-1].rstrip().endswith("-") and line.strip() and not out[-1].lstrip().startswith(("•", "◦")):
            out[-1] = out[-1].rstrip() + line.strip()
        else:
            out.append(line)
    return out


def from_german_gw(text: str) -> str:
    """German GW app export -> the English layout wh40kdc understands."""
    if not re.search(r"\bPunkte\b|Kontingentspunkte|Exportiert mit App-Version", text):
        return text
    out, skipping_errors = [], False
    for line in _join_wrapped(text.splitlines()):
        stripped = line.strip()
        # The app's own validation messages ("FEHLER") are not part of the list.
        if stripped == "FEHLER":
            skipping_errors = True
            continue
        if skipping_errors:
            if not stripped or stripped.startswith("•"):
                continue
            skipping_errors = False
        if stripped in _GERMAN_SECTIONS:
            out.append(_GERMAN_SECTIONS[stripped])
            continue
        m = re.match(r"^Angeschlossene Einheit\s+(\d+)$", stripped)
        if m:
            out.append(f"Attached Unit {m.group(1)}")
            continue
        if stripped in _GERMAN_DISPOSITIONS:
            out.append(_GERMAN_DISPOSITIONS[stripped])
            continue
        m = re.match(r"^(\s*)(\S.*?)\s*\(([\d.,]+)\s*Punkte\)\s*$", line)
        if m and m.group(2) in _GERMAN_BATTLE_SIZES:
            out.append(f"{m.group(1)}{_GERMAN_BATTLE_SIZES[m.group(2)]} ({m.group(3)} Points)")
            continue
        # "Cursed Legion und Sonnenfinsternis-Speerspitze (3 Kontingentspunkte)": one line each.
        m = re.match(r"^(.*?)\s*\((\d+)\s*Kontingentspunkte\)\s*$", stripped)
        if m:
            names = [_GERMAN_DETACHMENTS.get(n.strip(), n.strip()) for n in m.group(1).split(" und ")]
            out.extend(names[:-1])
            out.append(f"{names[-1]} ({m.group(2)} Detachment Points)")
            continue
        m = re.match(r"^(\s*•\s*)Angeschlossen als:\s*(\w+)(?:\s*\((\w+)\))?\s*$", line)
        if m:
            role = _GERMAN_ROLES.get(m.group(2), m.group(2))
            kind = f" ({_GERMAN_ROLES.get(m.group(3), m.group(3))})" if m.group(3) else ""
            out.append(f"{m.group(1)}Attached as: {role}{kind}")
            continue
        line = re.sub(r"\bPunkte\b", "pts", line)
        line = line.replace("Exportiert mit App-Version", "Exported with App Version")
        line = re.sub(r"^(\s*[•◦]\s*)Kriegsherr\s*$", r"\1Warlord", line)
        out.append(line)
    return "\n".join(out)


def import_list(text: str) -> dict:
    """Recognise a shared list. Returns {"recognized": False} for unknown text."""
    from wh40kdc.imports import try_import_roster

    normalized = from_german_gw(text or "")
    result = try_import_roster(normalized, dataset())
    if not result.get("ok"):
        return {"recognized": False, "reason": result.get("reason"), "message": result.get("message")}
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
