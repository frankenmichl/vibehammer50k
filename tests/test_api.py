"""HTTP API, including list generation against a fake Ollama."""
import database
from tests.rosters import VALID_NECRONS_POINTS, valid_necrons

GENERATE = {"faction_id": "necrons", "opponent_faction": "orks", "inventory_mode": "shopping",
            "ollama_url": "http://ollama.test:11434", "model": "fake:1b"}


def test_index_and_static(client):
    assert client.get("/").status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_factions_sorted_by_owned_models(client):
    client.post("/api/inventory/update", json={"faction_id": "orks", "unit_id": "gretchin",
                                               "unit_name": "Gretchin", "battle_ready": 11, "built": 0, "owned": 0})
    factions = client.get("/api/factions").json()
    assert factions[0] == {"id": "orks", "total_models": 11, "has_models": True}


def test_units_endpoint_merges_inventory(client):
    client.post("/api/inventory/update", json={"faction_id": "necrons", "unit_id": "overlord",
                                               "unit_name": "Overlord", "battle_ready": 1, "built": 0,
                                               "owned": 0, "notes": "Gold \"leaf\" <b>"})
    overlord = next(u for u in client.get("/api/units/necrons").json() if u["unit_id"] == "overlord")
    assert overlord["battle_ready"] == 1
    assert overlord["notes"] == 'Gold "leaf" <b>'
    assert "pts" in overlord["points"]


def test_inventory_rejects_negative_counts(client):
    r = client.post("/api/inventory/update", json={"faction_id": "necrons", "unit_id": "x", "unit_name": "x",
                                                   "battle_ready": -1, "built": 0, "owned": 0})
    assert r.status_code == 422


def test_meta_round_trip(client):
    body = {"preferred_detachments": ["Awakened Dynasty (3 DP)"], "core_combos": [], "avoid_units": []}
    assert client.post("/api/meta/necrons", json=body).status_code == 200
    assert client.get("/api/meta/necrons").json() == body


def test_missing_database_returns_503(client, monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "nope.db")
    r = client.get("/api/factions")
    assert r.status_code == 503 and "make db" in r.json()["detail"]


def test_ollama_models(client, fake_ollama):
    fake_ollama([])
    assert client.get("/api/ollama/models", params={"ollama_url": GENERATE["ollama_url"]}).json() == ["fake:1b"]


def test_generate_rejects_bad_input(client):
    assert client.post("/api/generate", json={**GENERATE, "inventory_mode": "bogus"}).status_code == 422
    assert client.post("/api/generate", json={**GENERATE, "points_limit": 0}).status_code == 422


def test_generate_without_models_in_collection(client):
    r = client.post("/api/generate", json={**GENERATE, "inventory_mode": "built"})
    assert r.status_code == 400 and "No playable units" in r.json()["detail"]


def test_generate_retries_until_valid(client, fake_ollama):
    bad = valid_necrons()
    bad["units"][1]["models"] = 7
    requests = fake_ollama(["this is not json", bad, valid_necrons()])

    data = client.post("/api/generate", json=GENERATE).json()

    assert data["valid"] is True and data["attempts"] == 3
    assert data["total_points"] == VALID_NECRONS_POINTS
    assert data["errors"] == []
    assert len(requests) == 3
    assert requests[1]["messages"][-1]["content"] == "Invalid JSON. Respond strictly with raw JSON."
    feedback = requests[2]["messages"][-1]["content"]
    assert "Invalid squad size for 'Necron Warriors'" in feedback
    assert "between 1920 and 2000 pts" in feedback


def test_prompt_contains_rules_context(client, fake_ollama):
    requests = fake_ollama([valid_necrons()])
    client.post("/api/generate", json=GENERATE)
    system, user = (m["content"] for m in requests[0]["messages"])
    assert "Awakened Dynasty (3 DP)" in system
    assert "Enhancement: Enaegic Dermal Bond" in system
    assert "Battle size: strike-force" in system
    assert "Can lead: Lokhust Destroyers (lokhust-destroyers)" in user
    assert "Gauss cannon(R:24\"" in user


def test_generate_keeps_best_attempt_when_never_valid(client, fake_ollama):
    under = valid_necrons()
    under["units"] = under["units"][:2]
    fake_ollama([under, "{}", "{}", "{}"])

    data = client.post("/api/generate", json=GENERATE).json()

    assert data["valid"] is False and data["attempts"] == 4
    assert len(data["units"]) == 2  # the real attempt, not the trailing empty ones
    assert any("under-strength" in e for e in data["errors"])


def test_generate_when_ollama_errors(client, fake_ollama):
    fake_ollama(["{}"], status_code=500)
    r = client.post("/api/generate", json=GENERATE)
    assert r.status_code == 502 and "Ollama request" in r.json()["detail"]
