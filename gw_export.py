"""A list laid out like the official Warhammer 40,000 app's export.

There is no import into the GW app, so the point is entering a list by hand:
the same sections in the same order (attached units, characters, battleline,
dedicated transports, fortifications, other datasheets), alphabetical within a
section, each unit as "Name (N pts)" with its models and wargear underneath.
The order and labels mirror real exports from the app (tests/fixtures/gw_*.txt),
in English or in a language from gw_languages.json.
"""
import re
from contextlib import closing

import database
from factions import SECTION_ORDER, dataset, label, rules_faction, section_of, unit_faction, wargear_names
from list_import import _languages

BATTLE_SIZE_NAMES = {"incursion": "Incursion", "strike-force": "Strike Force", "onslaught": "Onslaught",
                     "combat-patrol": "Combat Patrol"}

ENGLISH = {
    "points": "points", "detachment_points": "Detachment Points", "and": "and",
    "warlord": "Warlord", "enhancement": "Enhancement",
    "attached_unit": "Attached Unit", "attached_as": "Attached as",
    "roles": {"Leader": "Leader", "Support": "Support", "Bodyguard": "Bodyguard",
              "Character": "Character", "Battleline": "Battleline"},
}


def _labels(language: str) -> dict:
    """English labels, or a language pack turned around (English -> that language).
    Terms the pack doesn't know stay English."""
    if language == "en" or language not in _languages():
        return {**ENGLISH, "sections": {}, "battle_sizes": {}, "detachments": {}, "dispositions": {},
                "thousands": ","}
    pack = _languages()[language]
    flip = lambda d: {v: k for k, v in (d or {}).items()}  # noqa: E731
    return {
        "points": pack["points"], "detachment_points": pack["detachment_points"], "and": pack.get("and", "and"),
        "warlord": pack.get("warlord", "Warlord"),
        "enhancement": pack.get("enhancement", "Verbesserung" if language == "de" else "Enhancement"),
        "attached_unit": pack.get("attached_unit", "Attached Unit"),
        "attached_as": pack.get("attached_as", "Attached as"),
        "roles": {**ENGLISH["roles"], **flip(pack.get("roles"))},
        "sections": flip(pack.get("sections")),
        "battle_sizes": flip(pack.get("battle_sizes")),
        "detachments": flip(pack.get("detachments")),
        "dispositions": flip(pack.get("dispositions")),
        "thousands": "." if language == "de" else ",",
    }


def _points(n, labels) -> str:
    return f"{int(n or 0):,}".replace(",", labels["thousands"])


def _sort_key(name: str) -> str:
    return name.replace("’", "'").casefold()


def _section(keywords: str) -> str:
    return section_of(keywords)


def _unit_info(faction_id: str, unit_ids: set[str]) -> dict[str, dict]:
    """Keywords, model types and default weapon names per unit."""
    ds = dataset()
    info = {}
    with closing(database.get_connection()) as conn:
        keywords = dict(conn.execute(
            f"SELECT id, keywords FROM units WHERE faction_id = ? AND id IN ({','.join('?' * len(unit_ids))})",
            (unit_faction(faction_id), *unit_ids)))
        weapon_names = {}
        for uid, wid, name in conn.execute(
                f"SELECT unit_id, weapon_id, name FROM weapons WHERE unit_id IN ({','.join('?' * len(unit_ids))})",
                tuple(unit_ids)):
            weapon_names.setdefault(uid, {})[wid] = name
    for uid in unit_ids:
        view = ds.units.get_in_faction(uid, faction_id) or ds.units.get_in_faction(uid, unit_faction(faction_id))
        comp = (ds.unit_composition_of(view.raw) if view is not None else None) or {}
        models = [m for m in comp.get("models") or [] if isinstance(m, dict)]
        try:
            role = ds.effective_attachment_role(uid, faction_id=rules_faction(faction_id))
        except Exception:
            role = None
        info[uid] = {"keywords": keywords.get(uid, ""), "models": models,
                     "weapons": {**wargear_names(), **weapon_names.get(uid, {})}, "role": role}
    return info


def _chosen_lines(unit: dict) -> list[str]:
    """Wargear chosen in the editor, summed per model type as the app shows it:
    "• 6x Skorpekh Destroyer / ◦ 2x Plasmacyte / ◦ 6x Skorpekh hyperphase weapons"."""
    per_model: dict[str, dict] = {}
    for g in unit["wargear"]["groups"]:
        m = per_model.setdefault(g["model"], {"count": 0, "weapons": {}})
        m["count"] += g["count"]
        for w in g["weapons"]:
            m["weapons"][w["name"]] = m["weapons"].get(w["name"], 0) + w["count"] * g["count"]
    if unit["models"] <= 1:
        weapons = next(iter(per_model.values()), {"weapons": {}})["weapons"]
        return [f"• {n}x {w}" for w, n in sorted(weapons.items(), key=lambda kv: _sort_key(kv[0]))]
    lines = []
    for model, m in per_model.items():
        lines.append(f"• {m['count']}x {model}")
        lines += [f"   ◦ {n}x {w}" for w, n in sorted(m["weapons"].items(), key=lambda kv: _sort_key(kv[0]))]
    return lines


def _model_lines(unit: dict, info: dict) -> list[str]:
    """The bullets under a unit: model types with their wargear."""
    chosen = unit.get("wargear") or {}
    if chosen.get("groups"):
        return _chosen_lines(unit)
    if chosen.get("counts") and unit["models"] <= 1:   # single models come without groups
        names = {**wargear_names(), **info["weapons"]}
        pretty = {wid: names.get(wid, wid) for wid in chosen["counts"]}
        return [f"• {n}x {pretty[wid]}" for wid, n in sorted(chosen["counts"].items(),
                                                            key=lambda kv: _sort_key(pretty[kv[0]]))]
    loadout = [w.strip() for w in re.split(r",|\s\+\s|\band\b", unit.get("loadout") or "") if w.strip()]
    models = info["models"]
    count = unit["models"]
    if count <= 1 or len(models) <= 1 and count == 1:
        weapons = loadout or [info["weapons"].get(w, w) for w in (models[0].get("default_weapon_ids") if models else [])]
        return [f"• 1x {w}" for w in sorted(weapons, key=_sort_key)]   # the app sorts wargear by name
    lines = []
    # Several model types (a Nob and Boyz): the first ones at their minimum, the rest the bulk.
    remaining = count
    for i, m in enumerate(models):
        n = remaining if i == len(models) - 1 else min(m.get("min", 1), remaining)
        remaining -= n
        if n <= 0:
            continue
        lines.append(f"• {n}x {m.get('name')}")
        weapons = loadout if (i == len(models) - 1 and loadout) else \
            [info["weapons"].get(w, w) for w in m.get("default_weapon_ids") or []]
        weapons = sorted(weapons, key=_sort_key)
        lines += [f"   ◦ {w}" if loadout and i == len(models) - 1 else f"   ◦ {n}x {w}" for w in weapons]
    return lines


def gw_export(faction_id: str, result: dict, language: str = "en", name: str = "") -> dict:
    """{"header": [...], "sections": [{"title", "groups": [{"title"?, "units": [...]}]}], "text": "..."}"""
    labels = _labels(language)
    units = list(result.get("units") or [])
    info = _unit_info(faction_id, {u["unit_id"] for u in units}) if units else {}
    pts = labels["points"]

    def unit_block(u: dict, attached_as: str | None = None) -> dict:
        lines = []
        if attached_as:
            lines.append(f"• {labels['attached_as']}: {attached_as}")
        if u.get("is_warlord"):
            lines.append(f"• {labels['warlord']}")
        if u.get("enhancement"):
            e = u["enhancement"]
            lines.append(f"• {labels['enhancement']}: {e['name']} (+{e['points']} {pts})")
        lines += _model_lines(u, info[u["unit_id"]])
        return {"title": f"{u['name']} ({_points(u['points'], labels)} {pts})", "lines": lines, "unit_id": u["unit_id"]}

    # Attached units: per bodyguard unit its characters (Leader, then Support), then the unit.
    by_id: dict[str, list[int]] = {}
    for i, u in enumerate(units):
        by_id.setdefault(u["unit_id"], []).append(i)
    role_of = lambda i: (info[units[i]["unit_id"]].get("role") or "leader")  # noqa: E731
    groups_by_guard: dict[int, list[int]] = {}
    for i, u in enumerate(units):
        target = u.get("attached_to")
        if not target:
            continue
        options = [k for k in by_id.get(target, []) if k != i and k not in groups_by_guard.get(k, [])]
        # a unit that already has a character of the other role first, then a free one
        j = next((k for k in options if k in groups_by_guard
                  and role_of(i) not in {role_of(c) for c in groups_by_guard[k]}), None)
        if j is None:
            j = next((k for k in options if k not in groups_by_guard), None)
        if j is None:
            continue
        groups_by_guard.setdefault(j, []).append(i)
    used = {i for j, chars in groups_by_guard.items() for i in (j, *chars)}

    def character_label(i: int) -> str:
        role = role_of(i).capitalize()
        return f"{labels['roles'].get(role, role)} ({labels['roles']['Character']})"

    def bodyguard_label(j: int) -> str:
        kind = labels["roles"].get("Battleline") if _section(info[units[j]["unit_id"]]["keywords"]) == "BATTLELINE" else None
        return labels["roles"]["Bodyguard"] + (f" ({kind})" if kind else "")

    # The app orders attached units by their bodyguard: battleline first, then by name.
    guards = sorted(groups_by_guard, key=lambda j: (SECTION_ORDER.index(_section(info[units[j]["unit_id"]]["keywords"])),
                                                    _sort_key(units[j]["name"])))
    sections = []
    if guards:
        groups = []
        for n, j in enumerate(guards, start=1):
            chars = sorted(groups_by_guard[j], key=lambda i: role_of(i) != "leader")
            groups.append({"title": f"{labels['attached_unit']} {n}",
                           "units": [unit_block(units[i], character_label(i)) for i in chars]
                           + [unit_block(units[j], bodyguard_label(j))]})
        sections.append({"title": "ATTACHED UNITS", "groups": groups})
    rest: dict[str, list[dict]] = {}
    for i, u in enumerate(units):
        if i not in used:
            rest.setdefault(_section(info[u["unit_id"]]["keywords"]), []).append(u)
    for title in SECTION_ORDER[1:]:
        if title in rest:
            ordered = sorted(rest[title], key=lambda u: _sort_key(u["name"]))
            sections.append({"title": title, "groups": [{"units": [unit_block(u) for u in ordered]}]})
    for s in sections:
        s["title"] = labels["sections"].get(s["title"], s["title"])

    dets = [labels["detachments"].get(d["name"], d["name"]) for d in result.get("detachments") or []]
    dp = sum(d.get("detachment_points") or 0 for d in result.get("detachments") or [])
    disposition = result.get("force_disposition")
    disposition_name = None
    if disposition:
        english = " ".join(w if i and w in ("the", "and", "of") else w.capitalize()
                           for i, w in enumerate(disposition.split("-")))
        disposition_name = labels["dispositions"].get(english, english)
    size = BATTLE_SIZE_NAMES.get(result.get("battle_size") or "", result.get("battle_size") or "")
    joiner = f" {labels['and']} "
    header = [
        f"{name or label(faction_id)} ({_points(result.get('total_points'), labels)} {pts})",
        "",
        label(rules_faction(faction_id)),
        f"{joiner.join(dets)} ({dp} {labels['detachment_points']})" if dets else "",
        disposition_name or "",
        f"{labels['battle_sizes'].get(size, size)} ({_points(result.get('points_limit'), labels)} {pts})",
    ]
    header = [h for i, h in enumerate(header) if h or i == 1]

    text = list(header) + [""]
    for s in sections:
        text += [s["title"], ""]
        for g in s["groups"]:
            if g.get("title"):
                text += [g["title"], ""]
            for u in g["units"]:
                text += [u["title"], *[("  " + line) for line in u["lines"]], ""]
    return {"header": header, "sections": sections, "text": "\n".join(text).rstrip() + "\n"}
