"""The player's own armies: successor chapters and second armies of a faction."""
from tests.test_api import GENERATE
from tests.test_chapters import ba_roster


def create(client, name, base):
    r = client.post("/api/custom-factions", json={"name": name, "base": base})
    assert r.status_code == 200, r.json()
    return r.json()["id"]


def test_successor_chapter_is_listed_under_its_group(client):
    ft = create(client, "Flesh Tearers", "blood-angels")
    assert ft == "custom-flesh-tearers"
    factions = client.get("/api/factions").json()
    entry = next(f for f in factions if f["id"] == ft)
    assert entry["custom"] and entry["base"] == "blood-angels" and entry["base_name"] == "Blood Angels"
    assert entry["parent"] == "adeptus-astartes"
    ids = [f["id"] for f in factions]
    group = [f["id"] for f in factions if f["parent"] == "adeptus-astartes"]
    assert ids.index(ft) == ids.index(group[-1])            # own armies after the chapters


def test_successor_uses_base_rules_but_own_collection(client):
    ft = create(client, "Flesh Tearers", "blood-angels")
    client.post("/api/inventory/update", json={"faction_id": ft, "unit_id": "sanguinary-guard",
                                                "unit_name": "Sanguinary Guard", "battle_ready": 3, "built": 0, "owned": 0})
    units = {u["unit_id"]: u for u in client.get(f"/api/units/{ft}").json()}
    assert units["sanguinary-guard"]["battle_ready"] == 3 and units["sanguinary-guard"]["restricted_to"] == ""
    assert "logan-grimnar" not in units
    ba = {u["unit_id"]: u for u in client.get("/api/units/blood-angels").json()}
    assert ba["sanguinary-guard"]["battle_ready"] == 0      # Blood Angels' own collection is separate
    names = [d["name"] for d in client.get(f"/api/detachments/{ft}").json()["detachments"]]
    assert "Angelic Inheritors" in names


def test_generate_for_a_successor(client, fake_ollama):
    ft = create(client, "Flesh Tearers", "blood-angels")
    requests = fake_ollama([ba_roster()])
    data = client.post("/api/generate", json={**GENERATE, "faction_id": ft}).json()
    system, user = (m["content"] for m in requests[0]["messages"][:2])
    assert "'Flesh Tearers (Blood Angels)'" in system and "Angelic Inheritors" in system
    assert "ID: sanguinary-guard" in user
    assert [d["name"] for d in data["detachments"]] == ["Angelic Inheritors"]
    assert not any("chapter" in e.lower() for e in data["errors"]), data["errors"]


def test_second_necron_army_uses_necron_meta(client):
    own = create(client, "Szarekhan Dynasty", "necrons")
    presets = client.get(f"/api/detachments/{own}").json()["presets"]
    assert presets and presets[0]["detachments"] == ["Cursed Legion", "Skyshroud Spearhead"]
    entry = next(f for f in client.get("/api/factions").json() if f["id"] == own)
    assert entry["parent"] == "necrons"


def test_invalid_names_and_bases(client):
    create(client, "Flesh Tearers", "blood-angels")
    assert client.post("/api/custom-factions", json={"name": "flesh tearers", "base": "necrons"}).status_code == 400
    assert client.post("/api/custom-factions", json={"name": "Necrons", "base": "necrons"}).status_code == 400
    assert client.post("/api/custom-factions", json={"name": "Nope", "base": "squats"}).status_code == 400
    assert client.post("/api/custom-factions", json={"name": "Nope", "base": "custom-flesh-tearers"}).status_code == 400


def test_delete_removes_army_and_collection(client):
    ft = create(client, "Flesh Tearers", "blood-angels")
    client.post("/api/inventory/update", json={"faction_id": ft, "unit_id": "captain",
                                                "unit_name": "Captain", "battle_ready": 1, "built": 0, "owned": 0})
    assert client.delete(f"/api/custom-factions/{ft}").status_code == 200
    assert ft not in [f["id"] for f in client.get("/api/factions").json()]
    assert client.delete("/api/custom-factions/necrons").status_code == 404
    # a new army with the same name starts empty
    ft2 = create(client, "Flesh Tearers", "blood-angels")
    captain = next(u for u in client.get(f"/api/units/{ft2}").json() if u["unit_id"] == "captain")
    assert captain["battle_ready"] == 0
