"""Roster validation: our own checks plus the wh40kdc rules engine."""
import pytest

from database import fetch_detachments_for_faction, fetch_enhancements_for_faction, fetch_units_for_faction
from list_builder import validate_and_price_roster
from tests.rosters import VALID_NECRONS_POINTS, valid_necrons


@pytest.fixture(scope="module")
def necrons():
    return {
        "units": {u["unit_id"]: u for u in fetch_units_for_faction("necrons") if u["point_options"]},
        "detachments": fetch_detachments_for_faction("necrons"),
        "enhancements": fetch_enhancements_for_faction("necrons"),
    }


@pytest.fixture
def check(necrons):
    def _check(roster, *, mode="shopping", inventory=None, limit=2000, pool=99999):
        ok, errors, warnings, result = validate_and_price_roster(
            roster, "necrons", necrons["units"], necrons["detachments"], necrons["enhancements"],
            inventory or {}, limit, mode, pool,
        )
        return ok, errors, warnings, result
    return _check


def has_error(errors, text):
    return any(text in e for e in errors)


def test_valid_roster(check):
    ok, errors, warnings, result = check(valid_necrons())
    assert ok, errors
    assert result["total_points"] == VALID_NECRONS_POINTS
    assert result["detachments"] == [{"name": "Awakened Dynasty", "detachment_points": 3}]
    assert result["force_disposition"] in ("take-and-hold", "priority-assets")
    overlord = result["units"][0]
    assert overlord["enhancement"]["name"] == "Enaegic Dermal Bond"
    assert overlord["attached_to_name"] == "Necron Warriors"


def test_enhancement_cost_is_added_to_bearer(check, necrons):
    _, _, _, result = check(valid_necrons())
    overlord = result["units"][0]
    base = necrons["units"]["overlord"]["point_options"][0]["points"]
    assert overlord["points"] == base + overlord["enhancement"]["points"]


@pytest.mark.parametrize("payload", [["a", "list"], "a string", None, 42])
def test_non_object_response(check, payload):
    ok, errors, _, result = check(payload)
    assert not ok
    assert has_error(errors, "single JSON object")
    assert result["units"] == []


def test_malformed_unit_fields_do_not_crash(check):
    roster = {"detachments": "Awakened Dynasty", "units": [
        {"unit_id": "necron-warriors", "models": "six"},
        {"unit_id": "overlord", "models": 1, "is_warlord": "false"},
        "not an object",
        {"unit_id": "does-not-exist", "models": 1},
    ]}
    ok, errors, _, _ = check(roster)
    assert not ok
    assert has_error(errors, "'models' must be a positive integer")
    assert has_error(errors, "Missing a Warlord")  # "false" as a string is not true
    assert has_error(errors, "must be a JSON object")
    assert has_error(errors, "Unknown unit_id 'does-not-exist'")


def test_invalid_squad_size(check):
    roster = valid_necrons()
    roster["units"][1]["models"] = 7
    ok, errors, _, _ = check(roster)
    assert not ok and has_error(errors, "Invalid squad size for 'Necron Warriors' (7 models)")


def test_unknown_detachment(check):
    roster = valid_necrons()
    roster["detachments"] = ["Totally Made Up"]
    ok, errors, _, _ = check(roster)
    assert not ok and has_error(errors, "Unknown detachment 'Totally Made Up'")


def test_missing_detachment(check):
    roster = valid_necrons()
    del roster["detachments"]
    ok, errors, _, _ = check(roster)
    assert not ok and has_error(errors, "No detachment chosen")


def test_detachment_point_budget(check):
    roster = valid_necrons()
    roster["detachments"] = ["Awakened Dynasty", "Skyshroud Spearhead"]  # 3 + 1 DP
    ok, errors, _, _ = check(roster)
    assert not ok and has_error(errors, "Detachments cost 4 DP")


def test_enhancement_from_other_detachment(check):
    roster = valid_necrons()
    roster["units"][0]["enhancement"] = "Murdermind"  # Cursed Legion
    ok, errors, _, _ = check(roster)
    assert not ok and has_error(errors, "belongs to Cursed Legion")


@pytest.mark.parametrize("name", ["Deepening Madness", "deepening madness (upgrade)", "Deepening  Madness"])
def test_enhancement_name_matching_is_lenient(check, name):
    """The data says "Deepening Madness (Upgrade)"; models drop the suffix."""
    roster = valid_necrons()
    roster["detachments"] = ["Skyshroud Spearhead"]
    lord = next(u for u in roster["units"] if u["unit_id"] == "lokhust-lord")
    lord["enhancement"] = name
    _, errors, _, result = check(roster)
    assert not has_error(errors, "Unknown enhancement"), errors
    lord_out = next(u for u in result["units"] if u["unit_id"] == "lokhust-lord")
    assert lord_out["enhancement"]["name"] == "Deepening Madness (Upgrade)"


@pytest.mark.parametrize("a, b", [
    ("Lord\u2019s Will", "lord's will"),
    ("Deepening Madness (Upgrade)", "Deepening Madness"),
    ("  Veil  of Darkness ", "veil of darkness"),
])
def test_enhancement_key(a, b):
    from list_builder import enhancement_key
    assert enhancement_key(a) == enhancement_key(b)


def test_unknown_enhancement(check):
    roster = valid_necrons()
    roster["units"][0]["enhancement"] = "Sword of Plot Armour"
    ok, errors, _, _ = check(roster)
    assert not ok and has_error(errors, "Unknown enhancement")


def test_rules_engine_rejects_enhancement_on_epic_hero(check):
    roster = valid_necrons()
    roster["units"].append({"unit_id": "imotekh-the-stormlord", "models": 1, "enhancement": "Veil of Darkness"})
    ok, errors, _, _ = check(roster, limit=3000)
    assert not ok and has_error(errors, "[enhancement-on-epic-hero]")


def test_rules_engine_rejects_multiple_warlords(check):
    roster = valid_necrons()
    roster["units"][5]["is_warlord"] = True
    ok, errors, _, _ = check(roster)
    assert not ok and has_error(errors, "[multiple-warlords]")


def test_rules_engine_rejects_illegal_leader_attachment(check):
    roster = valid_necrons()
    roster["units"][5]["attached_to"] = "necron-warriors"  # Lokhust Lord cannot lead Warriors
    ok, errors, _, _ = check(roster)
    assert not ok and any("leader" in e for e in errors), errors


def test_attached_to_unit_not_in_roster(check):
    roster = valid_necrons()
    roster["units"][5]["attached_to"] = "lokhust-heavy-destroyers"
    ok, errors, _, _ = check(roster)
    assert not ok and has_error(errors, "not a (free) unit in the roster")


def test_points_limit_exceeded(check):
    ok, errors, _, _ = check(valid_necrons(), limit=1500)
    assert not ok and has_error(errors, "Points limit exceeded: 1980 / 1500")


def test_under_strength(check):
    roster = valid_necrons()
    roster["units"] = roster["units"][:2]
    ok, errors, _, _ = check(roster)
    assert not ok and has_error(errors, "under-strength")


def test_under_strength_target_respects_small_collections(check):
    roster = valid_necrons()
    roster["units"] = roster["units"][:2]
    # The whole collection is worth only 300 pts, so a small list is acceptable.
    _, errors, _, _ = check(roster, mode="owned", pool=300, inventory=stock(roster))
    assert not has_error(errors, "under-strength"), errors


def stock(roster, kind="battle_ready"):
    needed = {}
    for u in roster["units"]:
        needed[u["unit_id"]] = needed.get(u["unit_id"], 0) + u["models"]
    return {
        uid: {"models": {"battle_ready": 0, "built": 0, "owned": 0, kind: n}}
        for uid, n in needed.items()
    }


def test_copy_tiers_price_third_copy_higher(check):
    roster = valid_necrons()
    roster["units"] += [{"unit_id": "lokhust-destroyers", "models": 6}] * 2
    _, _, _, result = check(roster, limit=3000)
    prices = [u["points"] for u in result["units"] if u["unit_id"] == "lokhust-destroyers"]
    assert prices[0] == prices[1] < prices[2]


@pytest.mark.parametrize("mode,kind,ok_expected", [
    ("battle_ready", "battle_ready", True),
    ("battle_ready", "built", False),
    ("built", "built", True),
    ("built", "owned", False),
    ("owned", "owned", True),
    ("shopping", None, True),
])
def test_collection_modes(check, mode, kind, ok_expected):
    roster = valid_necrons()
    inv = stock(roster, kind) if kind else {}
    ok, errors, _, _ = check(roster, mode=mode, inventory=inv)
    assert ok == ok_expected, errors
    if not ok_expected:
        assert has_error(errors, "Insufficient models")


def test_hobby_gaps(check):
    roster = valid_necrons()
    inv = stock(roster)
    inv["necron-warriors"] = {"models": {"battle_ready": 20, "built": 20, "owned": 10}}  # need 60
    _, _, _, result = check(roster, inventory=inv)
    gap = next(g for g in result["gaps"] if g["name"] == "Necron Warriors")
    assert gap == {"name": "Necron Warriors", "needed": 60, "battle_ready": 20,
                   "to_paint": 20, "to_build": 10, "to_buy": 10}


def with_heavy_destroyers(loadout):
    roster = valid_necrons()
    roster["units"][-1] = {"unit_id": "lokhust-heavy-destroyers", "models": 3, "loadout": loadout}
    inv = stock(roster, "built")
    inv["lokhust-heavy-destroyers"]["builds"] = [
        {"count": 1, "magnetized": True, "weapons": []},
        {"count": 2, "magnetized": False, "weapons": ["Gauss destructor"]},
    ]
    return roster, inv


def test_builds_allow_matching_loadout(check):
    roster, inv = with_heavy_destroyers("Gauss destructor")
    ok, errors, _, _ = check(roster, mode="built", inventory=inv, limit=3000)
    assert not has_error(errors, "built model(s) can carry"), errors


def test_builds_reject_loadout_only_the_magnetized_model_has(check):
    roster, inv = with_heavy_destroyers("Enmitic exterminator")
    _, errors, _, _ = check(roster, mode="built", inventory=inv, limit=3000)
    assert has_error(errors, "only 1 built model(s) can carry it (builds: 1x magnetized, 2x [Gauss destructor])")


def test_builds_do_not_restrict_unbuilt_models_in_owned_mode(check):
    roster, inv = with_heavy_destroyers("Enmitic exterminator")
    _, errors, _, _ = check(roster, mode="owned", inventory=inv, limit=3000)
    assert not has_error(errors, "built model(s) can carry"), errors


def test_old_inventory_format_still_enforced(check):
    roster = valid_necrons()
    inv = stock(roster, "built")
    inv["necron-warriors"]["built_loadouts"] = ["Gauss reaper"]
    ok, errors, _, _ = check(roster, mode="built", inventory=inv)
    assert not ok and has_error(errors, "'Necron Warriors' loadout 'Gauss flayer'")

    inv["necron-warriors"]["magnetized"] = True
    del inv["necron-warriors"]["built_loadouts"]
    ok, errors, _, _ = check(roster, mode="built", inventory=inv)
    assert ok, errors


@pytest.fixture
def check_with_leaders(necrons):
    from database import fetch_leader_attachments
    leader_map = fetch_leader_attachments()

    def _check(roster):
        return validate_and_price_roster(
            roster, "necrons", necrons["units"], necrons["detachments"], necrons["enhancements"],
            {}, 2000, "shopping", 99999, leader_map,
        )
    return _check


def test_reversed_attachment_is_turned_around(check_with_leaders):
    roster = valid_necrons()
    roster["units"][5].pop("attached_to")                    # Lokhust Lord
    roster["units"][4]["attached_to"] = "lokhust-lord"       # Destroyers point at their leader
    ok, errors, warnings, result = check_with_leaders(roster)
    assert ok, errors
    assert result["units"][5]["attached_to_name"] == "Lokhust Destroyers"
    assert not any("attach" in w.lower() for w in warnings)  # fixed silently


def test_second_unit_pointing_at_a_busy_leader_stays_unled(check_with_leaders):
    roster = valid_necrons()
    roster["units"][5].pop("attached_to")
    roster["units"][4]["attached_to"] = "lokhust-lord"
    roster["units"].append({"unit_id": "lokhust-heavy-destroyers", "models": 1, "attached_to": "lokhust-lord"})
    roster["units"][9]["models"] = 1  # keep points in range: shrink nothing important
    _, errors, warnings, result = check_with_leaders(roster)
    assert not any("attached" in e for e in errors), errors
    assert any("already leads another unit" in w for w in warnings)


def test_without_leader_map_reversed_attachment_is_an_error(check):
    roster = valid_necrons()
    roster["units"][5].pop("attached_to")
    roster["units"][4]["attached_to"] = "lokhust-lord"
    ok, errors, _, _ = check(roster)
    assert not ok


def test_enhancement_keyword_mismatch_is_readable(check):
    """The real case: Destroyer Ankh is for Overlords / Command Barges only."""
    roster = valid_necrons()
    roster["detachments"] = ["Cursed Legion"]
    roster["units"][0]["enhancement"] = None  # Enaegic Dermal Bond is Awakened Dynasty
    lord = next(u for u in roster["units"] if u["unit_id"] == "lokhust-lord")
    lord["enhancement"] = "Destroyer Ankh"
    ok, errors, _, _ = check(roster)
    assert not ok
    assert ("'Lokhust Lord' can't take the enhancement 'Destroyer Ankh': "
            "only Catacomb Command Barge or Overlord can take it.") in errors
    assert not any("keyword group" in e for e in errors)


@pytest.mark.parametrize("raw, expected", [
    ("lokhust-lord", "lokhust-lord"),
    ("lokust-lord", "lokhust-lord"),            # seen live, repeated over all retries
    ("Lokhust Lord", "lokhust-lord"),           # a name instead of the id
    ("canoptek_wraiths", "canoptek-wraiths"),
    ("necron-warrior", "necron-warriors"),
    ("destroyer-lord", None),                   # not a near miss of anything
    ("sword-of-plot-armour", None),
])
def test_resolve_unit_id(necrons, raw, expected):
    from list_builder import resolve_unit_id
    assert resolve_unit_id(raw, necrons["units"]) == expected


def test_misspelled_ids_are_corrected_in_rosters(check):
    roster = valid_necrons()
    for u in roster["units"]:
        if u["unit_id"] == "lokhust-lord":
            u["unit_id"] = "lokust-lord"
            u["attached_to"] = "lokust-destroyers"
    ok, errors, _, result = check(roster)
    assert ok, errors
    lord = next(u for u in result["units"] if u["unit_id"] == "lokhust-lord")
    assert lord["attached_to_name"] == "Lokhust Destroyers"
