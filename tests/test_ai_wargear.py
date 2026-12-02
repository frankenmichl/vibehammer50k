"""The model's free-text wargear, read against the unit's options and completed
to a legal loadout. Wordings taken from real generated lists."""
import pytest

from tests.test_editor import check
from wargear import interpret_loadout


@pytest.mark.parametrize("faction, unit, models, text, summary", [
    ("necrons", "immortals", 10, "Gauss blaster", "10x Close combat weapon, 10x Gauss blaster"),
    ("necrons", "immortals", 10, "Tesla carbines", "10x Close combat weapon, 10x Tesla carbine"),
    ("necrons", "skorpekh-destroyers", 6, "Skorpekh hyperphase weapons, 2x Plasmacyte",
     "2x Plasmacyte, 6x Skorpekh hyperphase weapons"),
    # too many for the squad size: as many as allowed
    ("necrons", "skorpekh-destroyers", 3, "3x Plasmacyte", "1x Plasmacyte, 3x Skorpekh hyperphase weapons"),
    ("necrons", "tomb-blades", 3, "Particle beamer (2), Twin tesla carbine (1), Shadowloom",
     "3x Close combat weapon, 2x Particle beamer, 3x Shadowloom, 1x Twin tesla carbine"),
    # profile names in brackets, "with"
    ("necrons", "lokhust-lord", 1, "Staff of light [Ranged] with Resurrection orb", "1x Resurrection orb, 1x Staff of light"),
    # either/or but both named: one of them
    ("necrons", "lokhust-lord", 1, "Lord’s blade; Staff of light [Ranged]", "1x Lord’s blade"),
    # a bundle partner the model left out comes along; "+" shares the count
    ("iron-hands", "terminator-assault-squad", 5, "Thunder Hammer (2), Twin lightning claws (3)",
     "2x Storm shield, 2x Thunder Hammer, 3x Twin lightning claws"),
    ("iron-hands", "terminator-assault-squad", 5, "3x Thunder Hammer + Storm shield, 2x Twin lightning claws",
     "3x Storm shield, 3x Thunder Hammer, 2x Twin lightning claws"),
    # whole-unit choice written per model: the whole unit
    ("iron-hands", "aggressor-squad", 6, "Auto Boltstorm Gauntlets (3), Fragstorm Grenade Launcher (3)",
     "6x Auto Boltstorm Gauntlets, 6x Fragstorm Grenade Launcher, 6x Twin Power Fists"),
])
def test_reads_free_text(faction, unit, models, text, summary):
    assert interpret_loadout(faction, unit, models, text)["summary"] == summary


@pytest.mark.parametrize("text", ["", "Recommended weapon loadout", "Scythe of the Nightbringer"])
def test_nothing_choosable_keeps_the_standard_loadout(text):
    assert interpret_loadout("necrons", "immortals", 10, text) is None


def test_generated_lists_get_checked_wargear(client):
    roster = {"detachments": ["Awakened Dynasty"], "units": [
        {"unit_id": "overlord", "models": 1, "is_warlord": True},
        {"unit_id": "immortals", "models": 10, "loadout": "Tesla carbines"},
        {"unit_id": "ctan-shard-of-the-nightbringer", "models": 1, "loadout": "Scythe of the Nightbringer [Strike]"}]}
    data = check(client, roster)
    imm, ctan = data["units"][1], data["units"][2]
    assert imm["wargear"]["counts"]["tesla-carbine"] == 10 and imm["loadout"].endswith("10x Tesla carbine")
    # only fixed weapons named: the full standard loadout, not just the one weapon
    assert ctan["wargear"]["choices"] == {}
    assert ctan["loadout"] == "1x Gaze of death, 1x Scythe of the Nightbringer"


def test_mixed_whole_unit_choice_gives_a_hint(client):
    roster = {"detachments": ["Awakened Dynasty"], "units": [
        {"unit_id": "overlord", "models": 1, "is_warlord": True},
        {"unit_id": "immortals", "models": 10, "loadout": "5x Gauss blaster, 5x Tesla carbine"}]}
    data = check(client, roster)
    assert data["units"][1]["loadout"].endswith("10x Gauss blaster")
    assert ("'Immortals' can't mix Gauss blaster and Tesla carbine: all 10 took Gauss blaster. "
            "For both, field two squads of 5 (same points).") in data["warnings"]


def test_no_hint_for_a_clear_choice(client):
    roster = {"detachments": ["Awakened Dynasty"], "units": [
        {"unit_id": "overlord", "models": 1, "is_warlord": True},
        {"unit_id": "immortals", "models": 10, "loadout": "Tesla carbine"}]}
    assert not any("can't mix" in w for w in check(client, roster)["warnings"])


def test_units_without_wargear_text_get_the_standard_loadout(client):
    roster = {"detachments": ["Awakened Dynasty"], "units": [
        {"unit_id": "overlord", "models": 1, "is_warlord": True},
        {"unit_id": "immortals", "models": 5}]}          # as autofill adds them
    imm = check(client, roster)["units"][1]
    assert imm["loadout"] == "5x Close combat weapon, 5x Gauss blaster"
