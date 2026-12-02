"""Space Marine chapters: Astartes units and collection, the chapter's own detachments."""
from tests.test_api import GENERATE

BA = {**GENERATE, "faction_id": "blood-angels", "opponent_faction": "orks"}


def ba_roster():
    return {"detachments": ["Angelic Inheritors"], "units": [
        {"unit_id": "captain", "models": 1, "is_warlord": True},
        {"unit_id": "intercessor-squad", "models": 10},
        {"unit_id": "sanguinary-guard", "models": 3},   # Blood Angels only
    ]}


def test_chapters_follow_their_parent_in_the_faction_list(client):
    factions = client.get("/api/factions").json()
    ids = [f["id"] for f in factions]
    astartes = ids.index("adeptus-astartes")
    chapters = [f for f in factions if f["parent"] == "adeptus-astartes"]
    assert {"blood-angels", "space-wolves", "ultramarines"} <= {c["id"] for c in chapters}
    assert ids[astartes + 1:astartes + 1 + len(chapters)] == [c["id"] for c in chapters]
    assert next(f for f in factions if f["id"] == "blood-angels")["name"] == "Blood Angels"


def test_each_chapter_has_its_own_collection(client):
    r = client.post("/api/inventory/update", json={"faction_id": "blood-angels", "unit_id": "captain",
                                                    "unit_name": "Captain", "battle_ready": 1, "built": 0, "owned": 0})
    assert r.status_code == 200
    units = {u["unit_id"]: u for u in client.get("/api/units/blood-angels").json()}
    assert "sanguinary-guard" in units and units["sanguinary-guard"]["restricted_to"] == ""
    assert "logan-grimnar" not in units                      # Space Wolves only
    assert units["captain"]["battle_ready"] == 1
    # Ultramarines and plain Adeptus Astartes are separate armies
    ultramarines = {u["unit_id"]: u for u in client.get("/api/units/ultramarines").json()}
    assert ultramarines["captain"]["battle_ready"] == 0
    astartes = {u["unit_id"]: u for u in client.get("/api/units/adeptus-astartes").json()}
    assert astartes["captain"]["battle_ready"] == 0
    assert astartes["sanguinary-guard"]["restricted_to"] == "Blood Angels"
    counts = {f["id"]: f["total_models"] for f in client.get("/api/factions").json()}
    assert counts["blood-angels"] == 1 and counts["adeptus-astartes"] == 0


def test_chapter_detachments_include_their_own(client):
    names = [d["name"] for d in client.get("/api/detachments/blood-angels").json()["detachments"]]
    assert "Angelic Inheritors" in names and "Gladius Task Force" in names
    assert "Champions of Fenris" not in names                # Space Wolves


def test_generate_for_a_chapter(client, fake_ollama):
    requests = fake_ollama([ba_roster()])
    data = client.post("/api/generate", json=BA).json()
    user = requests[0]["messages"][1]["content"]
    system = requests[0]["messages"][0]["content"]
    assert "ID: sanguinary-guard" in user and "ID: logan-grimnar" not in user
    assert "Angelic Inheritors" in system and "Champions of Fenris" not in system
    assert [d["name"] for d in data["detachments"]] == ["Angelic Inheritors"]
    assert not any("unknown" in e.lower() or "chapter" in e.lower() for e in data["errors"]), data["errors"]


def test_chapter_unit_outside_its_chapter_is_not_offered(client, fake_ollama):
    requests = fake_ollama(["{}"] * 4)
    client.post("/api/generate", json={**BA, "faction_id": "space-wolves"})
    assert "ID: sanguinary-guard" not in requests[0]["messages"][1]["content"]


def test_datasheets_for_a_chapter(client):
    data = client.get("/api/datasheets/blood-angels", params={"units": "sanguinary-guard,captain"}).json()
    assert set(data) == {"sanguinary-guard", "captain"}


def test_generate_uses_the_chapters_own_collection(client, fake_ollama):
    client.post("/api/inventory/update", json={"faction_id": "blood-angels", "unit_id": "captain",
                                                "unit_name": "Captain", "battle_ready": 1, "built": 0, "owned": 0})
    client.post("/api/inventory/update", json={"faction_id": "blood-angels", "unit_id": "intercessor-squad",
                                                "unit_name": "Intercessor Squad", "battle_ready": 10, "built": 0, "owned": 0})
    requests = fake_ollama(["{}"] * 4)
    client.post("/api/generate", json={**BA, "inventory_mode": "battle_ready"})
    user = requests[0]["messages"][1]["content"]
    assert "ID: captain" in user and "ID: intercessor-squad" in user
    r = client.post("/api/generate", json={**BA, "faction_id": "ultramarines", "inventory_mode": "battle_ready"})
    assert r.status_code == 400                                # Ultramarines own nothing
