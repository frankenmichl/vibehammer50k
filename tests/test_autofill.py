"""Code-side topping up of rosters that are only short on points."""
import pytest

from autofill import autofill, meta_staples, only_short_on_points
from database import fetch_detachments_for_faction, fetch_enhancements_for_faction, fetch_units_for_faction
from roster_check import validate_and_price_roster
from meta import get_faction_meta
from tests.rosters import valid_necrons

GENERATE = {"faction_id": "necrons", "opponent_faction": "orks", "inventory_mode": "shopping",
            "ollama_url": "http://ollama.test:11434", "model": "fake:1b"}


@pytest.fixture(scope="module")
def ctx():
    units = {u["unit_id"]: u for u in fetch_units_for_faction("necrons") if u["point_options"]}
    return {
        "units": units,
        "detachments": fetch_detachments_for_faction("necrons"),
        "enhancements": fetch_enhancements_for_faction("necrons"),
    }


def make_validator(ctx, inventory=None, mode="shopping", pool=99999):
    def validate(roster):
        return validate_and_price_roster(roster, "necrons", ctx["units"], ctx["detachments"],
                                         ctx["enhancements"], inventory or {}, 2000, mode, pool)
    return validate


def short_roster(n_units):
    roster = valid_necrons()
    roster["units"] = roster["units"][:n_units]
    for u in roster["units"]:
        u.pop("enhancement", None)
    return roster


def run(ctx, roster, staples=(), avoid=(), **kw):
    return autofill(roster, make_validator(ctx, **kw), ctx["units"], ctx["enhancements"],
                    list(staples), set(avoid))


def test_only_short_on_points():
    assert only_short_on_points(["Roster is under-strength at 1 / 2000 pts."])
    assert not only_short_on_points([])
    assert not only_short_on_points(["Roster is under-strength ...", "Missing a Warlord"])


def test_meta_staples_resolve_to_unit_ids(ctx):
    staples = meta_staples(get_faction_meta("necrons"), ctx["units"])
    assert staples[:2] == ["nekrosor-ammentar", "canoptek-reanimator"]


def test_fills_into_points_window(ctx):
    ok, errors, _, result, notes = run(ctx, short_roster(8))
    assert ok, errors
    assert 1920 <= result["total_points"] <= 2000
    assert notes and all("pts)" in n for n in notes)
    assert any(u["auto"] for u in result["units"])


def test_never_adds_or_grows_the_same_datasheet_twice(ctx):
    _, _, _, result, _ = run(ctx, short_roster(5))
    added = [u["unit_id"] for u in result["units"] if u["auto"] in ("added", "upsized")]
    assert len(added) == len(set(added))


def test_prefers_meta_staples(ctx):
    staples = ["lokhust-heavy-destroyers", "canoptek-wraiths"]
    _, _, _, result, notes = run(ctx, short_roster(8), staples=staples)
    added = {u["unit_id"] for u in result["units"] if u["auto"] in ("added", "upsized")}
    assert added & set(staples), notes


def test_respects_avoid_list(ctx):
    avoid = set(ctx["units"]) - {"tomb-blades"}
    _, _, _, result, _ = run(ctx, short_roster(8), avoid=avoid)
    assert {u["unit_id"] for u in result["units"] if u["auto"] == "added"} <= {"tomb-blades"}


def test_respects_collection_stock(ctx):
    roster = short_roster(8)
    stock = {}
    for u in roster["units"]:
        stock.setdefault(u["unit_id"], {"models": {"battle_ready": 0, "built": 0, "owned": 0}})
        stock[u["unit_id"]]["models"]["built"] += u["models"]
    filled = run(ctx, roster, inventory=stock, mode="built", pool=99999)
    # Nothing beyond the collection may be added; enhancements are still possible.
    if filled:
        _, errors, _, result, _ = filled
        assert not any("Insufficient models" in e for e in errors)
        assert not any(u["auto"] == "added" for u in result["units"])


def test_leaves_other_errors_alone(ctx):
    roster = short_roster(4)
    roster["units"][0]["is_warlord"] = False
    assert run(ctx, roster) is None


def test_generate_uses_autofill_when_model_is_close(client, fake_ollama):
    requests = fake_ollama([short_roster(10)])  # ~1700 pts, otherwise legal
    data = client.post("/api/generate", json=GENERATE).json()
    assert data["valid"] is True and data["attempts"] == 1
    assert len(requests) == 1  # no second LLM round trip needed
    assert data["autofill"]
    assert 1920 <= data["total_points"] <= 2000


def test_generate_asks_model_again_when_far_short(client, fake_ollama):
    requests = fake_ollama([short_roster(2), valid_necrons()])  # ~500 pts: too far for autofill
    data = client.post("/api/generate", json=GENERATE).json()
    assert data["valid"] is True and data["attempts"] == 2 and data["autofill"] == []
    assert len(requests) == 2


def test_real_model_attempt_is_filled_with_staples_not_random_units(ctx):
    """qwen3.6's best attempt from a real run: 1565 pts, only short on points."""
    roster = {"detachments": ["Cursed Legion", "Skyshroud Spearhead"], "units": [
        {"unit_id": "nekrosor-ammentar", "models": 1, "is_warlord": True},
        {"unit_id": "lokhust-lord", "models": 1},
        {"unit_id": "lokhust-destroyers", "models": 6},
        {"unit_id": "ophydian-destroyers", "models": 6},
        {"unit_id": "skorpekh-destroyers", "models": 6},
        {"unit_id": "skorpekh-lord", "models": 1, "attached_to": "skorpekh-destroyers"},
        {"unit_id": "canoptek-reanimator", "models": 1},
        {"unit_id": "canoptek-scarab-swarms", "models": 6},
        {"unit_id": "canoptek-scarab-swarms", "models": 6},
        {"unit_id": "canoptek-spyders", "models": 2},
        {"unit_id": "canoptek-wraiths", "models": 6},
        {"unit_id": "deathmarks", "models": 10},
    ]}
    staples = meta_staples(get_faction_meta("necrons"), ctx["units"])
    ok, errors, _, result, notes = run(ctx, roster, staples=staples)
    assert ok, errors
    changed = {u["unit_id"] for u in result["units"] if u["auto"] in ("added", "upsized")}
    assert changed <= set(staples), notes
    assert "canoptek-scarab-swarms" not in changed


def test_added_squads_use_the_largest_size_of_their_points_tier(ctx):
    _, _, _, result, _ = run(ctx, short_roster(8), staples=["ophydian-destroyers"])
    for u in result["units"]:
        if u["auto"] == "added":
            tier_max = {o["models"] for o in ctx["units"][u["unit_id"]]["point_options"]}
            assert u["models"] in tier_max


def test_generate_drops_bad_enhancement_then_tops_up(client, fake_ollama):
    """The real case: a bogus enhancement used to block the autofill entirely."""
    roster = short_roster(10)
    roster["units"][0]["enhancement"] = "Sword of Plot Armour"
    requests = fake_ollama([roster])
    data = client.post("/api/generate", json=GENERATE).json()
    assert data["valid"] is True and len(requests) == 1
    assert any("Sword of Plot Armour" in w for w in data["warnings"])
    assert data["autofill"] and 1920 <= data["total_points"] <= 2000


def test_chapter_lists_get_chapter_units_and_new_staples_before_copies():
    """Real runs: a Blood Angels list with no Blood Angels unit, and autofill adding
    a second 10-man Terminator Assault Squad to every Space Marine list."""
    from list_builder import ArmyContext

    def unit(uid, n=1, **extra):
        return {"unit_id": uid, "models": n, **extra}
    ctx = ArmyContext("blood-angels", 2000, "shopping", None, None)
    roster = {"detachments": ["Gladius Task Force"], "units": [
        unit("librarian-in-phobos-armour", is_warlord=True, attached_to="incursor-squad"), unit("incursor-squad", 10),
        unit("scout-squad", 10), unit("eradicator-squad-with-melta-rifles", 6),
        unit("eradicator-squad-with-melta-rifles", 6), unit("terminator-assault-squad", 10),
        unit("storm-speeder-thunderstrike"), unit("impulsor")]}
    ok, _, _, result, notes = autofill(roster, ctx.validate, ctx.unit_lookup, ctx.enhancements, ctx.staples,
                                       ctx.avoid_ids, ctx.chapter_ids)
    assert ok
    added = [u["unit_id"] for u in result["units"][len(roster["units"]):]]
    assert len([a for a in added if a in ctx.chapter_ids]) >= 2
    assert "terminator-assault-squad" not in added


def test_added_characters_lead_a_unit():
    """Iron Hands' only chapter units are characters; added on their own they
    stood around without a unit to lead."""
    from list_builder import ArmyContext

    def unit(uid, n=1, **extra):
        return {"unit_id": uid, "models": n, **extra}
    ctx = ArmyContext("iron-hands", 2000, "shopping", None, None)
    roster = {"detachments": ["Gladius Task Force"], "units": [
        unit("librarian-in-phobos-armour", is_warlord=True, attached_to="incursor-squad"), unit("incursor-squad", 10),
        unit("scout-squad", 10), unit("eradicator-squad-with-melta-rifles", 6), unit("terminator-assault-squad", 10),
        unit("storm-speeder-thunderstrike"), unit("impulsor")]}
    ok, _, _, result, notes = autofill(roster, ctx.validate, ctx.unit_lookup, ctx.enhancements, ctx.staples,
                                       ctx.avoid_ids, ctx.chapter_ids, ctx.leader_map)
    assert ok
    added_characters = [u for u in result["units"][len(roster["units"]):] if u["unit_id"] in ctx.chapter_ids]
    assert added_characters and all(u.get("attached_to") for u in added_characters)
    assert any(" leading " in n for n in notes)


def test_enlarging_a_squad_beats_a_second_copy_that_finishes_sooner():
    """Real runs: autofill added a second 10-man Terminator Assault Squad (one
    step to the target) instead of enlarging the 5-man one already there."""
    from list_builder import ArmyContext

    def unit(uid, n=1, **extra):
        return {"unit_id": uid, "models": n, **extra}
    ctx = ArmyContext("iron-hands", 2000, "shopping", None, None)
    roster = {"detachments": ["Gladius Task Force"], "units": [
        unit("caanok-var", is_warlord=True, attached_to="terminator-assault-squad"), unit("terminator-assault-squad", 5),
        unit("librarian-in-phobos-armour", attached_to="incursor-squad"), unit("incursor-squad", 10),
        unit("scout-squad", 10), unit("eradicator-squad-with-melta-rifles", 6),
        unit("eradicator-squad-with-melta-rifles", 6), unit("storm-speeder-thunderstrike"), unit("impulsor"),
        unit("bladeguard-veteran-squad", 6), unit("ballistus-dreadnought")]}
    ok, _, _, result, notes = autofill(roster, ctx.validate, ctx.unit_lookup, ctx.enhancements, ctx.staples,
                                       ctx.avoid_ids, ctx.chapter_ids, ctx.leader_map)
    assert ok
    assert "Terminator Assault Squad enlarged 5 -> 10 models (+170 pts)" in notes
    assert sum(u["unit_id"] == "terminator-assault-squad" for u in result["units"]) == 1
