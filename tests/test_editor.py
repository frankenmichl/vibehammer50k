"""The manual list editor: options per unit and checking edited lists."""
from tests.rosters import VALID_NECRONS_POINTS, valid_necrons


def check(client, roster, **extra):
    r = client.post("/api/validate", json={"faction_id": "necrons", "roster": roster, **extra})
    assert r.status_code == 200, r.json()
    return r.json()


def test_an_unchanged_generated_list_checks_out(client):
    data = check(client, valid_necrons())
    assert data["valid"] and data["edited"] and data["total_points"] == VALID_NECRONS_POINTS
    assert data["units"][0]["attached_to_name"] == "Necron Warriors"
    assert all("stock" in u for u in data["units"])        # badges like for generated lists


def test_edits_are_judged(client):
    roster = valid_necrons()
    roster["units"][1]["models"] = 10                       # Warriors 20 -> 10: short on points
    data = check(client, roster)
    assert not data["valid"] and any("under-strength" in e for e in data["errors"])
    roster["units"][1]["models"] = 13                       # inside the 11-20 tier: same points
    assert check(client, roster)["total_points"] == VALID_NECRONS_POINTS


def test_units_not_in_the_collection_are_reported_not_rejected(client):
    data = check(client, valid_necrons(), inventory_mode="built")
    assert not data["valid"]
    assert any("Insufficient models" in e for e in data["errors"])
    assert not any("Unknown unit_id" in e for e in data["errors"])


def test_editor_options(client):
    opts = client.get("/api/editor-options/necrons").json()
    warriors = opts["units"]["necron-warriors"]
    assert warriors["sizes"][0] == 10 and warriors["sizes"][-1] == 20
    assert {t["points"] for t in warriors["tiers"]}
    lord = opts["units"]["lokhust-lord"]
    assert lord["warlord_eligible"] and "lokhust-destroyers" in lord["leads"]
    assert {"name": "Cursed Legion", "dp": 2, "dispositions": ["purge-the-foe"]} in opts["detachments"]
    dermal = next(e for e in opts["enhancements"] if e["name"] == "Enaegic Dermal Bond")
    assert dermal["detachment"] == "Awakened Dynasty" and dermal["points"] > 0


def test_editor_options_for_a_chapter(client):
    units = client.get("/api/editor-options/blood-angels").json()["units"]
    assert "sanguinary-guard" in units and "logan-grimnar" not in units


def test_an_edited_list_is_saved_as_a_new_version(client, fake_ollama):
    from tests.test_api import GENERATE
    fake_ollama([valid_necrons()])
    original = client.post("/api/generate", json=GENERATE).json()
    roster = valid_necrons()
    roster["units"][1]["models"] = 10
    edited = check(client, roster)
    r = client.post("/api/lists", json={"faction_id": "necrons", "opponent_faction": "orks",
                                        "edited_from": original["saved_id"], "result": edited})
    saved = r.json()
    assert saved["edited"] and saved["id"] != original["saved_id"]
    lists = client.get("/api/lists", params={"faction_id": "necrons"}).json()
    assert {l["id"] for l in lists} == {original["saved_id"], saved["id"]}      # the original stays
    assert client.post("/api/lists", json={"faction_id": "necrons", "result": {"units": []}}).status_code == 400


def test_a_new_empty_list(client):
    data = check(client, {"detachments": ["Cursed Legion", "Skyshroud Spearhead"], "units": []})
    assert not data["valid"] and data["errors"] == ["The list is still empty: add units with ＋ Add unit."]
    small = check(client, {"detachments": ["Cursed Legion", "Skyshroud Spearhead"], "units": [
        {"unit_id": "lokhust-lord", "models": 1, "is_warlord": True},
        {"unit_id": "lokhust-destroyers", "models": 6}]})
    assert small["total_points"] == 270 and any("under-strength" in e for e in small["errors"])


def test_editor_hints_for_people_not_models(client):
    data = check(client, {"detachments": [], "units": []})
    assert data["errors"] == ["Pick at least one detachment above.", "The list is still empty: add units with ＋ Add unit."]
    data = check(client, {"detachments": [], "units": [{"unit_id": "overlord", "models": 1, "is_warlord": True}]})
    assert "Pick at least one detachment above." in data["errors"]


def test_units_carry_their_app_section(client):
    data = check(client, valid_necrons())
    sections = {u["unit_id"]: u["section"] for u in data["units"]}
    assert sections["overlord"] == "CHARACTERS" and sections["technomancer"] == "CHARACTERS"
    assert sections["necron-warriors"] == "BATTLELINE"
    assert sections["ghost-ark"] == "DEDICATED TRANSPORTS"
    assert sections["monolith"] == "OTHER DATASHEETS"


def test_an_attachment_written_both_ways_is_no_warning(client):
    """Seen in real runs: Jain Zar -> Howling Banshees and Banshees -> Jain Zar."""
    roster = valid_necrons()
    leader = next(u for u in roster["units"] if u.get("attached_to"))
    led = next(u for u in roster["units"] if u["unit_id"] == leader["attached_to"])
    led["attached_to"] = leader["unit_id"]
    data = check(client, roster)
    assert data["units"][0]["attached_to"] == leader["attached_to"]
    assert not any("Ignored 'attached_to'" in w for w in data["warnings"])
