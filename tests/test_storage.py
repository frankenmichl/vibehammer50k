"""inventory.json / meta_guides.json persistence."""
import json
import threading

from inventory import get_faction_model_counts, load_inventory, update_unit_inventory
from meta import get_faction_meta, save_faction_meta


def save(unit_id, ready=0, built=0, owned=0, magnetized=False, loadouts=(), notes=""):
    return update_unit_inventory("necrons", unit_id, unit_id.title(), ready, built, owned,
                                 magnetized, list(loadouts), notes)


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


def test_loadouts_are_cleaned_and_dropped_when_magnetized(data_files):
    save("necron-warriors", ready=10, loadouts=[" Gauss reaper ", "Gauss reaper", ""])
    assert units(data_files)[0]["built_loadouts"] == ["Gauss reaper"]
    save("necron-warriors", ready=10, magnetized=True, loadouts=["Gauss reaper"])
    assert units(data_files)[0]["built_loadouts"] == []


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
