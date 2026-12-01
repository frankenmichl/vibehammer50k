"""Regression tests for the wh40kdc -> SQLite import."""
import sqlite3

import pytest

from database import (
    fetch_all_faction_ids,
    fetch_detachments_for_faction,
    fetch_enhancements_for_faction,
    fetch_leader_attachments,
    fetch_units_for_faction,
    format_stats,
    parse_points_options,
)


@pytest.fixture
def db(test_db):
    conn = sqlite3.connect(test_db)
    yield conn
    conn.close()


def test_shared_datasheets_are_kept_per_faction(db):
    # Rhino exists in several factions; a bare-id primary key used to drop all but one.
    factions = {r[0] for r in db.execute("SELECT faction_id FROM units WHERE id = 'rhino'")}
    assert len(factions) > 1


def test_every_dataset_unit_is_stored(db):
    from wh40kdc import Dataset
    assert db.execute("SELECT COUNT(*) FROM units").fetchone()[0] == len(list(Dataset.embedded().units))


def test_weapon_profiles_have_real_stats(db):
    rows = db.execute(
        "SELECT range, attacks, skill, strength, ap, damage FROM weapons WHERE unit_id = 'lokhust-destroyers'"
    ).fetchall()
    assert ("24\"", "3", "3+", "5", "-2", "2") in rows
    blank = db.execute("SELECT COUNT(*) FROM weapons WHERE strength = '-'").fetchone()[0]
    assert blank == 0


def test_unit_stats_are_stored():
    overlord = next(u for u in fetch_units_for_faction("necrons") if u["unit_id"] == "overlord")
    assert overlord["stats"].startswith("M")
    assert "T" in overlord["stats"] and "Sv" in overlord["stats"]


def test_detachments_and_enhancements_are_imported():
    dets = {d["name"]: d for d in fetch_detachments_for_faction("necrons")}
    assert dets["Awakened Dynasty"]["detachment_points"] == 3
    assert "take-and-hold" in dets["Awakened Dynasty"]["force_dispositions"]

    enh = {e["name"]: e for e in fetch_enhancements_for_faction("necrons")}
    assert enh["Enaegic Dermal Bond"]["detachment"] == "Awakened Dynasty"
    assert enh["Enaegic Dermal Bond"]["points"] > 0


def test_leader_attachments_are_imported():
    assert "lokhust-destroyers" in fetch_leader_attachments()["lokhust-lord"]


def test_faction_list():
    ids = fetch_all_faction_ids()
    assert "necrons" in ids and "adeptus-astartes" in ids


def test_parse_points_options_handles_ranges_and_copy_tiers():
    opts = parse_points_options(
        '[{"cost": 190, "models": 4, "models_max": 6, "unit_count_max": 2, "unit_count_min": 1},'
        ' {"cost": 220, "models": 4, "models_max": 6, "unit_count_max": null, "unit_count_min": 3}]'
    )
    assert opts == [
        {"models_min": 4, "models": 6, "points": 190, "unit_count_min": 1, "unit_count_max": 2},
        {"models_min": 4, "models": 6, "points": 220, "unit_count_min": 3, "unit_count_max": 99},
    ]


@pytest.mark.parametrize("raw", ["not json", "{}", "[1, 2]", '[{"models": 5}]'])
def test_parse_points_options_rejects_garbage(raw):
    assert parse_points_options(raw) == []


def test_format_stats():
    line = format_stats('[{"M": 10, "T": 5, "Sv": 3, "invuln_sv": 4, "W": 3, "Ld": 6, "OC": 2}]')
    assert line == "M10 T5 Sv3+ 4++ W3 Ld6+ OC2"
    assert format_stats("garbage") == ""


def test_warlord_flags():
    units = {u["unit_id"]: u for u in fetch_units_for_faction("necrons")}
    assert units["overlord"]["warlord_eligible"] is True
    assert units["ctan-shard-of-the-void-dragon"]["warlord_eligible"] is False
    assert units["necron-warriors"]["warlord_eligible"] is False
    custodes = {u["unit_id"]: u for u in fetch_units_for_faction("adeptus-custodes")}
    assert custodes["trajann-valoris"]["supreme_commander"] is True


def test_warlord_flags_agree_with_rules_engine(db):
    """Our precomputed flag must match what wh40kdc says when a unit is made Warlord."""
    from wh40kdc import Dataset
    from wh40kdc.data.roster import validate_roster_core

    ds = Dataset.embedded()
    codes = {"cannot-be-warlord", "warlord-not-character"}
    mismatches = []
    for faction_id, unit_id, eligible in db.execute("SELECT faction_id, id, warlord_eligible FROM units"):
        result = validate_roster_core({
            "faction_id": faction_id, "battle_size": None, "detachment_ids": [],
            "units": [{"unit_id": unit_id, "model_count": 1, "is_warlord": True, "counts": {}}],
        }, ds)
        rules_ok = not any(v["code"] in codes for v in result["army"])
        if rules_ok != bool(eligible):
            mismatches.append((faction_id, unit_id))
    assert mismatches == []


def test_chapter_locked_units_are_flagged():
    units = {u["unit_id"]: u for u in fetch_units_for_faction("adeptus-astartes")}
    assert units["marneus-calgar"]["restricted_to"] == "Ultramarines"
    assert units["deathwatch-terminator-squad"]["restricted_to"] == "Deathwatch"
    assert units["intercessor-squad"]["restricted_to"] == ""
    assert all(u["restricted_to"] == "" for u in fetch_units_for_faction("necrons"))


def test_enhancement_restrictions_cover_all_forms():
    from build_db import enhancement_restrictions
    names = {"captain": "Captain"}
    assert enhancement_restrictions({"keyword_restrictions": ["Destroyer Cult", "Mounted"]}, names) == "Destroyer Cult + Mounted"
    assert enhancement_restrictions(
        {"keyword_restriction_groups": [["Catacomb Command Barge"], ["Overlord"]]}, names
    ) == "Catacomb Command Barge or Overlord"
    assert enhancement_restrictions(
        {"keyword_restrictions": ["Captain"], "datasheet_restriction_groups": [{"unit_id": "captain"}]}, names
    ) == "Captain"
    assert enhancement_restrictions({"datasheet_restriction_groups": [{"unit_id": "captain", "keywords": ["Gravis"]}]},
                                    names) == "Captain with Gravis"
    assert enhancement_restrictions({"keyword_restrictions": []}, names) == ""


def test_destroyer_ankh_restriction_reaches_the_db():
    import sqlite3
    import database
    row = sqlite3.connect(database.DB_PATH).execute(
        "SELECT restrictions FROM enhancements WHERE name = 'Destroyer Ankh'").fetchone()
    assert row == ("Catacomb Command Barge or Overlord",)
