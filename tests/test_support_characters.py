"""Support characters (e.g. a Lieutenant in Phobos Armour) must join a unit,
and may join one that already has a Leader. Found in a real Iron Hands run:
the repair only tried unled units and gave up."""
from list_builder import ArmyContext
from repair import fix_roster


def U(unit_id, models=1, **extra):
    return {"unit_id": unit_id, "models": models, **extra}


def test_a_support_character_joins_a_unit_with_a_leader():
    ctx = ArmyContext("iron-hands", 2000, "shopping", None, None)
    roster = {"detachments": ["Gladius Task Force"], "units": [
        U("incursor-squad", 5), U("librarian-in-phobos-armour", attached_to="incursor-squad", is_warlord=True),
        U("lieutenant-in-phobos-armour", attached_to="incursor-squad")]}
    assert not [e for e in ctx.validate(roster)[1] if "under-strength" not in e]
    # but not a second Leader
    roster["units"].append(U("captain-in-phobos-armour", attached_to="incursor-squad"))
    assert any("not a (free) unit" in e for e in ctx.validate(roster)[1])


def test_repair_moves_a_stranded_support_character():
    ctx = ArmyContext("iron-hands", 2000, "shopping", None, None)
    roster = {"detachments": ["Gladius Task Force"], "units": [
        U("terminator-assault-squad", 5, is_warlord=True),
        U("librarian-in-terminator-armour", attached_to="terminator-assault-squad"),
        U("captain-in-terminator-armour", attached_to="terminator-assault-squad"),
        U("incursor-squad", 5), U("librarian-in-phobos-armour", attached_to="incursor-squad"),
        U("scout-squad", 5), U("lieutenant-in-phobos-armour", attached_to="scout-squad")]}
    fixed, notes = fix_roster(roster, ctx.validate, ctx.unit_lookup, ctx.leader_map, max_over=200)
    assert "Lieutenant in Phobos Armour now leads Incursor Squad" in notes
    assert not [e for e in ctx.validate(fixed)[1] if "under-strength" not in e]


def test_gw_export_groups_leader_and_support_with_their_unit(client):
    from tests.test_editor import check  # noqa: F401  (client fixture setup)
    roster = {"detachments": ["Gladius Task Force"], "units": [
        U("incursor-squad", 5), U("lieutenant-in-phobos-armour", attached_to="incursor-squad"),
        U("librarian-in-phobos-armour", attached_to="incursor-squad", is_warlord=True)]}
    result = client.post("/api/validate", json={"faction_id": "iron-hands", "roster": roster}).json()
    out = client.post("/api/export/gw", json={"faction_id": "iron-hands", "roster": result}).json()
    [group] = out["sections"][0]["groups"]
    assert [u["title"].split(" (")[0] for u in group["units"]] == [
        "Librarian in Phobos Armour", "Lieutenant in Phobos Armour", "Incursor Squad"]
    assert [u["lines"][0] for u in group["units"]] == [
        "• Attached as: Leader (Character)", "• Attached as: Support (Character)", "• Attached as: Bodyguard"]
    assert len(out["sections"]) == 1     # nobody left over under Characters


def test_repair_drops_copies_over_the_datasheet_limit():
    """Seen in a real run: eight Eradicator squads (max 3) to reach the points."""
    ctx = ArmyContext("iron-hands", 2000, "shopping", None, None)
    roster = {"detachments": ["Gladius Task Force"], "units": [
        U("captain-in-terminator-armour", is_warlord=True), U("terminator-assault-squad", 5)]
        + [U("eradicator-squad-with-melta-rifles", 3) for _ in range(8)]}
    fixed, notes = fix_roster(roster, ctx.validate, ctx.unit_lookup, ctx.leader_map, max_over=200)
    assert notes == ["Left out 5 extra Eradicator Squad with melta rifles (at most 3)"]
    assert sum(u["unit_id"] == "eradicator-squad-with-melta-rifles" for u in fixed["units"]) == 3


def test_idle_characters_are_attached_by_the_app():
    """Seen in a real run: a Blood Angels Captain next to free squads, leading nobody.
    The app attaches it instead of asking the model again."""
    from tests.rosters import valid_necrons
    ctx = ArmyContext("necrons", 2000, "shopping", None, None)
    roster = valid_necrons()                       # a legal list, its leaders detached
    for u in roster["units"]:
        if u["unit_id"] in ("overlord", "lokhust-lord"):
            u.pop("attached_to", None)
    ok, errors, warnings, result = ctx.validate(roster)
    assert ok, errors
    assert ctx.idle_leaders(result)
    fixed = ctx.attach_idle(result)
    assert not ctx.idle_leaders(fixed)
    leads = {u["name"]: u.get("attached_to_name") for u in fixed["units"]}
    assert leads["Overlord"] == "Necron Warriors" and leads["Lokhust Lord"] == "Lokhust Destroyers"
    assert any("now leads Lokhust Destroyers" in w for w in fixed["warnings"])


def test_a_result_turns_back_into_its_roster():
    from roster_check import roster_from_result
    ctx = ArmyContext("necrons", 2000, "shopping", None, None)
    from tests.rosters import valid_necrons
    _, _, _, result = ctx.validate(valid_necrons())
    again = ctx.validate(roster_from_result(result))[3]
    assert [(u["unit_id"], u["models"], u.get("attached_to")) for u in again["units"]] == \
        [(u["unit_id"], u["models"], u.get("attached_to")) for u in result["units"]]
    assert again["total_points"] == result["total_points"]


def test_repair_detaches_every_transport_that_claims_to_lead():
    """Real run: two Drop Pods 'attached' to Terminators were reported as one
    problem, so detaching one at a time never helped and the list failed."""
    ctx = ArmyContext("space-wolves", 2000, "shopping", None, None)
    roster = {"detachments": ["Gladius Task Force"], "units": [
        U("logan-grimnar", is_warlord=True), U("terminator-assault-squad", 10), U("terminator-assault-squad", 5),
        U("drop-pod", attached_to="terminator-assault-squad"), U("drop-pod", attached_to="terminator-assault-squad")]}
    fixed, notes = fix_roster(roster, ctx.validate, ctx.unit_lookup, ctx.leader_map, max_over=200)
    assert notes == ["Drop Pod no longer attached to other units (only leaders can be)"]
    assert not any(u.get("attached_to") for u in fixed["units"] if u["unit_id"] == "drop-pod")


def test_autofill_takes_ids_the_rules_check_accepts_loosely():
    """Real run: the model wrote 'cadian-command-squad-2'; the rules check accepted
    it as Cadian Command Squad, autofill crashed on it."""
    from autofill import autofill
    ctx = ArmyContext("astra-militarum", 2000, "shopping", None, None)
    roster = {"detachments": [ctx.prompt_detachments[0]["name"]], "units": [
        U("lord-solar-leontus", is_warlord=True), U("cadian-command-squad-2", 5), U("cadian-shock-troops", 20)]}
    ok, errors, _, result = ctx.validate(roster)
    if not all(e.startswith("Roster is under-strength") for e in errors):
        import pytest
        pytest.skip(f"not only short on points here: {errors}")
    filled = autofill(roster, ctx.validate, ctx.unit_lookup, ctx.enhancements, ctx.staples, ctx.avoid_ids,
                      ctx.chapter_ids, ctx.leader_map)
    assert filled is not None and filled[0]


def test_repair_leaves_out_a_unit_when_well_over_but_never_core_or_warlord():
    """Real run: Iron Hands 230 points over in every attempt; shrinking squads
    alone couldn't fix it."""
    from tests.rosters import valid_necrons
    ctx = ArmyContext("necrons", 2000, "shopping", None, None)
    roster = valid_necrons()
    roster["units"].append(U("canoptek-doomstalker"))            # +~150 over the limit
    roster["units"].append(U("canoptek-spyders", 2))
    _, _, _, result = ctx.validate(roster)
    over = result["total_points"] - 2000
    assert over > 100, over
    keep = frozenset({"monolith"})
    fixed, notes = fix_roster(roster, ctx.validate, ctx.unit_lookup, ctx.leader_map, max_over=300, keep=keep)
    assert any(n.startswith("Left out") for n in notes), notes
    kept = [u["unit_id"] for u in fixed["units"]]
    assert "monolith" in kept and any(u.get("is_warlord") for u in fixed["units"])
    assert ctx.validate(fixed)[3]["total_points"] <= 2000


def test_repair_leaves_out_units_the_model_made_up():
    """Real run (qwen3-coder): 'deathwatch-veterans' in an Iron Hands list, kept for
    three attempts; nothing could repair it and the list failed."""
    ctx = ArmyContext("iron-hands", 2000, "shopping", None, None)
    roster = {"detachments": ["Gladius Task Force"], "units": [
        U("captain-in-terminator-armour", is_warlord=True), U("terminator-assault-squad", 10),
        U("deathwatch-veterans", 5)]}
    fixed, notes = fix_roster(roster, ctx.validate, ctx.unit_lookup, ctx.leader_map, max_over=300)
    assert notes == ["Left out deathwatch-veterans (not a unit of this army)"]
    assert [u["unit_id"] for u in fixed["units"]] == ["captain-in-terminator-armour", "terminator-assault-squad"]
