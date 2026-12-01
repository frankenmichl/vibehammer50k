"""Build wh40k.db from the embedded wh40kdc (11th edition) dataset.

Unit, weapon and ability ids are only unique *within* a faction (a Rhino exists
for several factions), so every table is keyed by (faction_id, id).
"""
import json
import os
import sqlite3

from wh40kdc import Dataset

from config import DB_PATH

SCHEMA = """
CREATE TABLE units (
    faction_id TEXT NOT NULL,
    id TEXT NOT NULL,
    name TEXT,
    keywords TEXT,
    faction_keywords TEXT,
    points_json TEXT,
    stats_json TEXT,
    warlord_eligible INTEGER NOT NULL DEFAULT 0,
    supreme_commander INTEGER NOT NULL DEFAULT 0,
    restricted_to TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (faction_id, id)
);

CREATE TABLE weapons (
    faction_id TEXT NOT NULL,
    unit_id TEXT NOT NULL,
    weapon_id TEXT NOT NULL,
    profile TEXT NOT NULL,
    name TEXT,
    type TEXT,
    range TEXT,
    attacks TEXT,
    skill TEXT,
    strength TEXT,
    ap TEXT,
    damage TEXT,
    keywords TEXT,
    PRIMARY KEY (faction_id, unit_id, weapon_id, profile)
);

CREATE TABLE abilities (
    faction_id TEXT NOT NULL,
    unit_id TEXT NOT NULL,
    ability_id TEXT NOT NULL,
    name TEXT,
    phases TEXT,
    description TEXT,
    PRIMARY KEY (faction_id, unit_id, ability_id)
);

CREATE TABLE detachments (
    faction_id TEXT NOT NULL,
    id TEXT NOT NULL,
    name TEXT,
    detachment_points INTEGER,
    force_dispositions TEXT,
    PRIMARY KEY (faction_id, id)
);

CREATE TABLE enhancements (
    faction_id TEXT NOT NULL,
    id TEXT NOT NULL,
    detachment_id TEXT,
    detachment TEXT,
    name TEXT,
    points INTEGER,
    restrictions TEXT,
    description TEXT,
    PRIMARY KEY (faction_id, id)
);

CREATE TABLE leader_attachments (
    leader_id TEXT NOT NULL,
    bodyguard_id TEXT NOT NULL,
    PRIMARY KEY (leader_id, bodyguard_id)
);

CREATE INDEX idx_units_name ON units(name);
CREATE INDEX idx_weapons_unit ON weapons(faction_id, unit_id);
"""


def fmt_keyword(kw) -> str:
    if isinstance(kw, dict):
        name = str(kw.get("keyword_id", ""))
        value = (kw.get("parameters") or {}).get("value")
        return f"{name} {value}" if value is not None else name
    return str(kw)


def fmt_range(rng) -> str:
    if isinstance(rng, (int, float)):
        return f'{rng}"'
    return str(rng if rng is not None else "-")


def fmt_skill(stats: dict) -> str:
    skill = stats.get("BS", stats.get("WS"))
    return f"{skill}+" if isinstance(skill, int) else str(skill if skill is not None else "-")


def describe_ability(ability) -> str:
    if ability is None:
        return ""
    try:
        return ability.describe()
    except Exception:
        return str(ability.raw.get("community_notes", "")) if hasattr(ability, "raw") else ""


def enhancement_restrictions(enh: dict, unit_names: dict) -> str:
    """Who may take an enhancement, as readable text ("" = any eligible character).

    Mirrors wh40kdc's meets_enhancement_groups: the bearer needs every keyword
    of one keyword group (the flat keyword_restrictions count as one group),
    or must be one of the listed datasheets.
    """
    groups = enh.get("keyword_restriction_groups")
    if groups is None:
        flat = enh.get("keyword_restrictions")
        groups = [flat] if flat else []
    options = [" + ".join(fmt_keyword(k) for k in group) for group in groups if group]
    for d in enh.get("datasheet_restriction_groups") or []:
        name = unit_names.get(d.get("unit_id"), d.get("unit_id") or "?")
        keywords = d.get("keywords") or []
        options.append(name + (" with " + " + ".join(fmt_keyword(k) for k in keywords) if keywords else ""))
    return " or ".join(dict.fromkeys(options))


def warlord_flags(ds, unit) -> tuple[bool, bool]:
    """(can be Warlord, is a Supreme Commander) from the per-model composition
    flags, mirroring wh40kdc.data.roster_warlord. Detachments that grant a
    Warlord are not considered here; the rules check still covers them."""
    rows = (ds.unit_composition_of(unit.raw) or {}).get("models") or []
    barred = bool(rows) and all(m.get("cannot_be_warlord") is True for m in rows)
    is_character = (
        unit.raw.get("role") in ("character", "epic-hero") or "Character" in (unit.keywords or [])
    )
    can_lead = is_character or any(m.get("can_be_non_character_warlord") is True for m in rows)
    supreme = any(
        m.get("is_supreme_commander") is True and m.get("cannot_be_warlord") is not True for m in rows
    )
    return can_lead and not barred, supreme and not barred


FACTION_RESTRICTION_CODES = {"unit-chapter-mismatch", "unit-excluded-from-faction"}


def faction_restriction(ds, unit) -> str:
    """Why the unit's own faction cannot field it, e.g. 'Ultramarines' for
    Marneus Calgar in the shared Space Marine pool; '' if it can."""
    from wh40kdc.data.roster import validate_roster_core

    result = validate_roster_core({
        "faction_id": unit.faction_id, "battle_size": None, "detachment_ids": [],
        "units": [{"unit_id": unit.id, "model_count": 1, "is_warlord": False, "counts": {}}],
    }, ds)
    if not any(v["code"] in FACTION_RESTRICTION_CODES for v in result["army"]):
        return ""
    faction = ds.factions.get(unit.faction_id)
    own = set((faction.raw.get("keywords") if faction else None) or [])
    return ", ".join(k for k in (unit.faction_keywords or []) if k not in own) or "another faction"


def build_sqlite_from_40kdc(db_path=DB_PATH) -> None:
    print("Loading embedded 40kdc dataset (11th Edition)...")
    ds = Dataset.embedded()

    tmp_path = f"{db_path}.tmp"
    if os.path.exists(tmp_path):
        os.remove(tmp_path)
    conn = sqlite3.connect(tmp_path)
    cur = conn.cursor()
    cur.executescript(SCHEMA)

    unit_count = weapon_count = ability_count = 0
    for unit in ds.units:
        f_id = unit.faction_id
        can_be_warlord, supreme = warlord_flags(ds, unit)
        cur.execute(
            "INSERT INTO units VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                f_id,
                unit.id,
                unit.name,
                ", ".join(unit.keywords or []),
                ", ".join(unit.faction_keywords or []),
                json.dumps(unit.points or [], ensure_ascii=False),
                json.dumps(unit.profiles or [], ensure_ascii=False),
                int(can_be_warlord),
                int(supreme),
                faction_restriction(ds, unit),
            ),
        )
        unit_count += 1

        for weapon in unit.weapons or []:
            for idx, prof in enumerate(weapon.profiles or []):
                stats = prof.get("stats", {})
                cur.execute(
                    "INSERT OR IGNORE INTO weapons VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        f_id,
                        unit.id,
                        weapon.id,
                        prof.get("name") or str(idx),
                        weapon.name,
                        weapon.type,
                        fmt_range(prof.get("range")),
                        str(stats.get("A", "-")),
                        fmt_skill(stats),
                        str(stats.get("S", "-")),
                        str(stats.get("AP", "-")),
                        str(stats.get("D", "-")),
                        ", ".join(fmt_keyword(k) for k in prof.get("keywords") or []),
                    ),
                )
                weapon_count += 1

        for ab in unit.abilities or []:
            cur.execute(
                "INSERT OR IGNORE INTO abilities VALUES (?, ?, ?, ?, ?, ?)",
                (
                    f_id,
                    unit.id,
                    ab.id,
                    ab.name,
                    ", ".join(str(p) for p in (ab.phases or [])),
                    describe_ability(ab),
                ),
            )
            ability_count += 1

    # Detachments and enhancements are plain dicts. Enhancements are linked to a
    # faction through the detachment that lists them (chapter detachments such as
    # Gladius exist once per chapter).
    enh_by_id = {e["id"]: e for e in ds.enhancements}
    unit_names = {u.id: u.name for u in ds.units}
    det_count = enh_count = 0
    for det in ds.detachments:
        f_id = det["faction_id"]
        cur.execute(
            "INSERT OR IGNORE INTO detachments VALUES (?, ?, ?, ?, ?)",
            (
                f_id,
                det["id"],
                det["name"],
                det.get("detachment_points"),
                json.dumps(det.get("force_dispositions") or []),
            ),
        )
        det_count += 1
        for enh_id in det.get("enhancement_ids") or []:
            enh = enh_by_id.get(enh_id)
            if not enh:
                continue
            try:
                ability = ds.abilities.get_any(enh.get("ability_id")) if enh.get("ability_id") else None
            except Exception:
                ability = None
            cur.execute(
                "INSERT OR IGNORE INTO enhancements VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    f_id,
                    enh_id,
                    det["id"],
                    det["name"],
                    enh["name"],
                    int(enh.get("cost") or 0),
                    enhancement_restrictions(enh, unit_names),
                    describe_ability(ability),
                ),
            )
            enh_count += cur.rowcount

    for la in ds.leader_attachments:
        for bg_id in la.get("eligible_bodyguard_ids") or []:
            cur.execute(
                "INSERT OR IGNORE INTO leader_attachments VALUES (?, ?)",
                (la["leader_id"], bg_id),
            )

    conn.commit()
    f_count = cur.execute("SELECT COUNT(DISTINCT faction_id) FROM units").fetchone()[0]
    conn.close()
    os.replace(tmp_path, db_path)

    print(
        f"Done! Stored {unit_count} units across {f_count} factions, {weapon_count} weapon profiles, "
        f"{ability_count} abilities, {det_count} detachments and {enh_count} enhancements."
    )


if __name__ == "__main__":
    build_sqlite_from_40kdc()
