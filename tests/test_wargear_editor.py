"""Choosing wargear in the editor: steppers within the data's limits, the rest
filled in to a legal loadout, impossible choices explained."""
from list_import import _join_wrapped, import_list
from tests.test_editor import check
from tests.test_gw_export import APP_EXPORT


def skorpekhs(models, wargear):
    return {"detachments": ["Awakened Dynasty"], "units": [
        {"unit_id": "overlord", "models": 1, "is_warlord": True},
        {"unit_id": "skorpekh-destroyers", "models": models, "wargear": wargear}]}


def test_bounds_follow_the_squad_size(client):
    b3 = client.get("/api/wargear/necrons/skorpekh-destroyers?models=3").json()
    b6 = client.get("/api/wargear/necrons/skorpekh-destroyers?models=6").json()
    plasma = lambda b: next(i for i in b["items"] if i["id"] == "plasmacyte")  # noqa: E731
    assert (plasma(b3)["min"], plasma(b3)["max"]) == (0, 1)
    assert (plasma(b6)["min"], plasma(b6)["max"]) == (0, 2)
    assert b6["choosable"] and b6["items"][0]["id"] == "plasmacyte"   # choices first


def test_chosen_wargear_is_completed_and_shown(client):
    data = check(client, skorpekhs(6, {"plasmacyte": 2}))
    sk = data["units"][1]
    assert sk["wargear"]["counts"] == {"plasmacyte": 2, "skorpekh-hyperphase-weapons": 6}
    assert sk["loadout"] == "2x Plasmacyte, 6x Skorpekh hyperphase weapons"
    assert not any("wargear" in e for e in data["errors"])


def test_impossible_wargear_is_explained(client):
    data = check(client, skorpekhs(3, {"plasmacyte": 2}))
    assert not data["valid"]
    assert any("at most 1 × Plasmacyte with 3 models" in e for e in data["errors"])


def test_gw_export_matches_the_app_with_chosen_wargear(client):
    """With the wargear from the app's export chosen, our export equals the app's,
    line by line (the wargear choices included)."""
    data = import_list(APP_EXPORT)
    ids = {u["name"]: u["unit_id"] for u in data["units"]}
    roster = {"detachments": data["detachments"], "units": [
        {"unit_id": u["unit_id"], "models": u["models"], "is_warlord": u["is_warlord"],
         "attached_to": ids.get(u["leads"]) if u["leads"] else None,
         "wargear": u["wargear_counts"] or None} for u in data["units"]]}
    result = check(client, roster, force_disposition=data["force_disposition"])
    assert result["valid"], result["errors"]
    out = client.post("/api/export/gw", json={"faction_id": "necrons", "roster": result,
                                              "language": "de", "name": "Test"}).json()
    app = [line.rstrip() for line in _join_wrapped(APP_EXPORT.splitlines()) if not line.startswith("Exportiert")]
    while app and not app[-1]:
        app.pop()   # the blank line before the app's "Exported with" footer
    assert app == [line.rstrip() for line in out["text"].splitlines()]


def test_whole_unit_choices_are_one_switch(client):
    b = client.get("/api/wargear/necrons/immortals?models=10").json()
    [group] = b["uniform"]
    assert [o["label"] for o in group["options"]] == ["Gauss blaster", "Tesla carbine"]
    tesla = group["options"][1]["set"]
    assert tesla == {"gauss-blaster": 0, "tesla-carbine": 10}
    roster = {"detachments": ["Awakened Dynasty"], "units": [
        {"unit_id": "overlord", "models": 1, "is_warlord": True},
        {"unit_id": "immortals", "models": 10, "wargear": tesla}]}
    imm = check(client, roster)["units"][1]
    assert imm["loadout"] == "10x Close combat weapon, 10x Tesla carbine"
    # mixing is not allowed for Immortals
    roster["units"][1]["wargear"] = {"gauss-blaster": 5, "tesla-carbine": 5}
    assert not check(client, roster)["valid"]


def test_bounds_name_the_items_that_replace_each_other(client):
    """Stepping a gauss reaper onto 20 flayers must release the flayers (else 21 weapons)."""
    b = client.get("/api/wargear/necrons/necron-warriors?models=20").json()
    assert ["gauss-flayer", "gauss-reaper"] in b["alternatives"]
    roster = {"detachments": ["Awakened Dynasty"], "units": [
        {"unit_id": "overlord", "models": 1, "is_warlord": True},
        {"unit_id": "necron-warriors", "models": 20, "wargear": {"gauss-reaper": 1}}]}
    assert check(client, roster)["units"][1]["loadout"] == "20x Close combat weapon, 19x Gauss flayer, 1x Gauss reaper"
