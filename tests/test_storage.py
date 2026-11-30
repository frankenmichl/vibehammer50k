"""inventory.json / meta_guides.json persistence."""
import json
import threading

from inventory import (
    clean_builds,
    describe_builds,
    get_faction_model_counts,
    load_inventory,
    models_for_loadout,
    unit_builds,
    update_unit_inventory,
)
from meta import get_faction_meta, save_faction_meta


def save(unit_id, ready=0, built=0, owned=0, builds=(), notes=""):
    return update_unit_inventory("necrons", unit_id, unit_id.title(), ready, built, owned,
                                 list(builds), notes)


def units(data_files):
    return json.loads(data_files["inventory"].read_text())["factions"]["necrons"]["units"]


def test_missing_inventory_is_empty():
    assert load_inventory() == {"factions": {}}


def test_update_and_counts(data_files):
    assert save("necron-warriors", ready=10, built=5, owned=5) == 20
    save("overlord", ready=1)
    assert get_faction_model_counts(load_inventory()) == {"necrons": 21}
    assert [u["unit_id"] for u in units(data_files)] == ["necron-warriors", "overlord"]  # sorted by name


def test_negative_counts_are_clamped(data_files):
    assert save("overlord", ready=-3, built=2) == 2
    assert units(data_files)[0]["models"] == {"battle_ready": 0, "built": 2, "owned": 0}


def test_empty_entries_are_removed(data_files):
    save("overlord", ready=1)
    save("overlord")
    assert units(data_files) == []


HEAVY_DESTROYERS = [
    {"count": 1, "magnetized": True, "weapons": []},
    {"count": 2, "magnetized": False, "weapons": ["Gauss destructor"]},
]


def test_builds_are_stored(data_files):
    save("lokhust-heavy-destroyers", built=3, builds=HEAVY_DESTROYERS)
    assert units(data_files)[0]["builds"] == HEAVY_DESTROYERS
    assert "magnetized" not in units(data_files)[0]


def test_clean_builds():
    assert clean_builds([
        {"count": 2, "weapons": [" Gauss reaper ", "Gauss reaper", ""]},
        {"count": 3, "weapons": ["Gauss reaper"]},           # merged with the first
        {"count": 1, "magnetized": True, "weapons": ["x"]},  # magnetized drops weapons
        {"count": 0, "magnetized": True},                    # empty group
        {"count": 4, "weapons": []},                         # nothing glued: not a build
    ]) == [
        {"count": 1, "magnetized": True, "weapons": []},
        {"count": 5, "magnetized": False, "weapons": ["Gauss reaper"]},
    ]


def test_old_whole_unit_fields_are_converted():
    models = {"battle_ready": 2, "built": 1, "owned": 4}
    assert unit_builds({"models": models, "magnetized": True}) == [
        {"count": 3, "magnetized": True, "weapons": []}]
    assert unit_builds({"models": models, "built_loadouts": ["Gauss reaper"]}) == [
        {"count": 3, "magnetized": False, "weapons": ["Gauss reaper"]}]
    assert unit_builds({"models": models}) == []


def test_models_for_loadout():
    builds = clean_builds(HEAVY_DESTROYERS)
    assert describe_builds(builds) == "1x magnetized, 2x [Gauss destructor]"
    assert models_for_loadout(builds, 3, "Gauss destructor") == 3
    assert models_for_loadout(builds, 3, "Enmitic exterminator") == 1
    assert models_for_loadout(builds, 5, "Enmitic exterminator") == 3  # 2 built, loadout unrecorded


def test_concurrent_saves_do_not_lose_updates(data_files):
    ids = [f"unit-{i:02d}" for i in range(40)]
    threads = [threading.Thread(target=save, args=(uid, 1)) for uid in ids]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(u["unit_id"] for u in units(data_files)) == ids


def test_writes_leave_no_temp_files(data_files):
    save("overlord", ready=1)
    save_faction_meta("necrons", {"preferred_detachments": [], "core_combos": [], "avoid_units": []})
    leftovers = [p.name for p in data_files["inventory"].parent.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


def test_meta_round_trip_keeps_other_factions():
    save_faction_meta("necrons", {"preferred_detachments": ["X"], "core_combos": [], "avoid_units": ["Y"]})
    assert get_faction_meta("necrons")["avoid_units"] == ["Y"]
    assert get_faction_meta("orks")["preferred_detachments"]  # untouched


def test_meta_default_for_unknown_faction():
    assert get_faction_meta("squats") == {"preferred_detachments": [], "core_combos": [], "avoid_units": []}
