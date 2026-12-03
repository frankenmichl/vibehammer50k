"""Small app-side fixes for nearly-legal rosters (repair.fix_roster)."""
import pytest

from database import (fetch_detachments_for_faction, fetch_enhancements_for_faction,
                      fetch_leader_attachments, fetch_units_for_faction)
from roster_check import validate_and_price_roster
from repair import fix_roster
from tests.rosters import valid_necrons


@pytest.fixture(scope="module")
def ctx():
    return {
        "units": {u["unit_id"]: u for u in fetch_units_for_faction("necrons") if u["point_options"]},
        "detachments": fetch_detachments_for_faction("necrons"),
        "enhancements": fetch_enhancements_for_faction("necrons"),
        "leaders": fetch_leader_attachments(),
    }


def fix(ctx, roster, max_over=200):
    def validate(r):
        return validate_and_price_roster(r, "necrons", ctx["units"], ctx["detachments"], ctx["enhancements"],
                                         {}, 2000, "shopping", 99999, ctx["leaders"])
    fixed = fix_roster(roster, validate, ctx["units"], ctx["leaders"], max_over)
    return (fixed, validate(fixed[0])) if fixed else (None, None)


def unit(roster, unit_id):
    return next(u for u in roster["units"] if u["unit_id"] == unit_id)


def test_legal_roster_is_left_alone(ctx):
    (roster, notes), (ok, *_ ) = fix(ctx, valid_necrons())
    assert ok and notes == [] and roster == valid_necrons()


def test_leader_on_a_unit_it_cannot_lead_is_moved(ctx):
    bad = valid_necrons()
    unit(bad, "lokhust-lord")["attached_to"] = "necron-warriors"
    (roster, notes), (ok, errors, _, _) = fix(ctx, bad)
    assert ok, errors
    assert unit(roster, "lokhust-lord")["attached_to"] == "lokhust-destroyers"
    assert notes == ["Lokhust Lord now leads Lokhust Destroyers"]


def test_support_character_left_alone_is_attached(ctx):
    bad = valid_necrons()
    unit(bad, "technomancer").pop("attached_to")     # must lead a unit (seen live)
    (roster, notes), (ok, errors, _, _) = fix(ctx, bad)
    assert ok, errors
    assert unit(roster, "technomancer")["attached_to"]
    assert len(notes) == 1 and notes[0].startswith("Technomancer now leads")


def test_small_overshoot_loses_as_little_as_possible(ctx):
    over = valid_necrons()
    over["units"].append({"unit_id": "canoptek-scarab-swarms", "models": 3})   # 1980 + 40 = 2020
    (roster, notes), (ok, errors, _, result) = fix(ctx, over)
    assert ok, errors
    assert result["total_points"] <= 2000
    # Dropping the 15-25 pt enhancement beats shrinking a squad by a lot.
    assert result["total_points"] >= 1980 and len(notes) == 1, notes


def test_far_over_the_limit_is_left_to_the_model(ctx):
    over = valid_necrons()
    over["units"].append({"unit_id": "monolith", "models": 1})                 # +420
    assert fix(ctx, over, max_over=200) == (None, None)


def test_unfixable_problems_return_none(ctx):
    bad = valid_necrons()
    bad["units"][0]["is_warlord"] = False                                      # no Warlord
    assert fix(ctx, bad) == (None, None)


def test_cheaper_sizes_jump_to_the_largest_size_of_a_cheaper_tier():
    from repair import _cheaper_sizes
    poxwalkers = {"point_options": [{"models_min": 10, "models": 10, "points": 65, "unit_count_min": 1},
                                    {"models_min": 11, "models": 20, "points": 130, "unit_count_min": 1}]}
    assert _cheaper_sizes(poxwalkers, 20) == [10]      # 20 -> 19 would save nothing
    assert _cheaper_sizes(poxwalkers, 10) == []
    lokhust = {"point_options": [{"models_min": 1, "models": 1, "points": 40}, {"models_min": 2, "models": 2, "points": 55},
                                 {"models_min": 3, "models": 3, "points": 80}, {"models_min": 4, "models": 6, "points": 190},
                                 {"models_min": 4, "models": 6, "points": 220, "unit_count_min": 3}]}
    assert _cheaper_sizes(lokhust, 6) == [3, 2, 1]


def test_non_leader_claiming_an_attachment_is_detached(ctx):
    bad = valid_necrons()
    bad["units"][1]["attached_to"] = "monolith"         # Necron Warriors "attached" to a Monolith
    (roster, notes), (ok, errors, _, _) = fix(ctx, bad)
    assert ok, errors
    assert notes == ["Necron Warriors is no longer attached to Monolith"]


def test_warlord_moves_to_an_eligible_character(ctx):
    bad = valid_necrons()
    bad["units"][0]["is_warlord"] = False
    unit(bad, "monolith")["is_warlord"] = True           # seen live: a C'tan Shard as Warlord
    (roster, notes), (ok, errors, _, _) = fix(ctx, bad)
    assert ok, errors
    assert len(notes) == 1 and notes[0].endswith("is now the Warlord instead of Monolith")


def test_only_the_bad_enhancement_is_removed(ctx):
    roster = valid_necrons()                             # Overlord: Enaegic Dermal Bond (Awakened Dynasty)
    unit(roster, "lokhust-lord")["enhancement"] = "Murdermind"   # Cursed Legion: not ours
    (fixed, notes), (ok, errors, _, _) = fix(ctx, roster)
    assert ok, errors
    assert fixed["units"][0]["enhancement"] == "Enaegic Dermal Bond"
    assert notes == ["Removed enhancement 'Murdermind' from Lokhust Lord"]


def small_cursed_legion():
    """~935 pts with Cursed Legion + Skyshroud Spearhead: 3 DP, too many for Incursion."""
    return {"detachments": ["Cursed Legion", "Skyshroud Spearhead"], "units": [
        {"unit_id": "lokhust-lord", "models": 1, "is_warlord": True, "attached_to": "lokhust-destroyers"},
        {"unit_id": "lokhust-destroyers", "models": 6},
        {"unit_id": "skorpekh-destroyers", "models": 6},
        {"unit_id": "ophydian-destroyers", "models": 6},
        {"unit_id": "ctan-shard-of-the-void-dragon", "models": 1},
    ]}


def test_detachments_over_the_dp_budget_are_trimmed(ctx):
    """Seen live: an Incursion list with Cursed Legion + Skyshroud (3 DP of 2)."""
    from roster_check import validate_and_price_roster

    def validate(r):
        return validate_and_price_roster(r, "necrons", ctx["units"], ctx["detachments"], ctx["enhancements"],
                                         {}, 1000, "shopping", 99999, ctx["leaders"])
    ok, errors, _, _ = validate(small_cursed_legion())
    assert any("Detachments cost 3 DP" in e for e in errors)
    roster, notes = fix_roster(small_cursed_legion(), validate, ctx["units"], ctx["leaders"], max_over=100)
    ok, errors, _, result = validate(roster)
    assert not any("Detachments cost" in e for e in errors), errors
    assert len(roster["detachments"]) == 1
    assert notes[0].startswith("Dropped the detachment")
