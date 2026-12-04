"""HTTP API, including list generation against a fake Ollama."""
import database
from tests.rosters import VALID_NECRONS_POINTS, valid_necrons

GENERATE = {"faction_id": "necrons", "opponent_faction": "orks", "inventory_mode": "shopping",
            "ollama_url": "http://ollama.test:11434", "model": "fake:1b"}


def test_index_and_static(client):
    assert client.get("/").status_code == 200
    assert client.get("/static/js/main.js").status_code == 200


def test_factions_sorted_by_owned_models(client):
    client.post("/api/inventory/update", json={"faction_id": "orks", "unit_id": "gretchin",
                                               "unit_name": "Gretchin", "battle_ready": 11, "built": 0, "owned": 0})
    factions = client.get("/api/factions").json()
    assert factions[0] == {"id": "orks", "name": "Orks", "parent": None, "base": None, "base_name": None,
                           "custom": False, "game": None, "total_models": 11, "has_models": True}
    names = {f["id"]: f["name"] for f in factions}
    assert names["tau-empire"] == "T’au Empire" and names["emperors-children"] == "Emperor’s Children"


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
    got = client.get("/api/meta/necrons").json()
    assert {k: got[k] for k in body} == body
    assert got["source_faction"] == "necrons" and got["inherited"] is False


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
    assert requests[1]["messages"][-1]["content"].startswith("That was not valid JSON")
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
    assert "Can lead: lokhust-destroyers" in user        # ids only: the names are in the list
    assert "Gauss cannon(R:24\"" in user


def test_generate_keeps_best_attempt_when_never_valid(client, fake_ollama):
    no_warlord = valid_necrons()
    no_warlord["units"] = no_warlord["units"][:2]
    no_warlord["units"][0]["is_warlord"] = False  # a rules error, so autofill must not kick in
    fake_ollama([no_warlord, "{}", "{}", "{}"])

    data = client.post("/api/generate", json=GENERATE).json()

    assert data["valid"] is False and data["attempts"] == 4
    assert len(data["units"]) == 2  # the real attempt, not the trailing empty ones
    assert any("Warlord" in e for e in data["errors"])
    assert data["autofill"] == []


def test_generate_when_ollama_errors(client, fake_ollama):
    fake_ollama(['model "fake:1b" not found'], status_code=404)
    r = client.post("/api/generate", json=GENERATE)
    assert r.status_code == 502
    assert 'HTTP 404: model "fake:1b" not found' in r.json()["detail"]


def test_generate_timeout_has_readable_error(client, fake_ollama):
    import httpx
    fake_ollama([httpx.ReadTimeout("")])
    r = client.post("/api/generate", json=GENERATE)
    assert r.status_code == 502
    assert "no response for 300s (ReadTimeout)" in r.json()["detail"]


def test_generate_streams_and_sets_think(client, fake_ollama):
    requests = fake_ollama([valid_necrons(), valid_necrons()])
    assert client.post("/api/generate", json=GENERATE).json()["valid"] is True
    assert client.post("/api/generate", json={**GENERATE, "think": True}).json()["valid"] is True
    assert [r["stream"] for r in requests] == [True, True]
    assert [r["think"] for r in requests] == [False, True]


def test_prompt_marks_warlord_eligibility(client, fake_ollama):
    requests = fake_ollama([valid_necrons()])
    client.post("/api/generate", json=GENERATE)
    lines = requests[0]["messages"][1]["content"].splitlines()
    overlord = next(l for l in lines if l.startswith("- ID: overlord |"))
    ctan = next(l for l in lines if l.startswith("- ID: ctan-shard-of-the-void-dragon |"))
    assert "| Warlord-eligible" in overlord
    assert "Warlord-eligible" not in ctan


def test_retry_feedback_is_concrete(client, fake_ollama):
    bad = {"detachments": ["Awakened Dynasty"], "units": [
        {"unit_id": "ctan-shard-of-the-void-dragon", "models": 1, "is_warlord": True},
        {"unit_id": "overlord", "models": 1},
        {"unit_id": "necron-warriors", "models": 10},
    ]}
    requests = fake_ollama([bad, valid_necrons()])
    assert client.post("/api/generate", json=GENERATE).json()["valid"] is True

    feedback = requests[1]["messages"][-1]["content"]
    assert "[cannot-be-warlord]" in feedback
    assert "- 1x ctan-shard-of-the-void-dragon = " in feedback and "[WARLORD]" in feedback
    assert "POINTS: add" in feedback
    assert "WARLORD: set is_warlord on exactly one of: overlord." in feedback


def test_app_fixes_an_illegal_attachment_itself(client, fake_ollama):
    bad = valid_necrons()
    bad["units"][5]["attached_to"] = "necron-warriors"       # Lokhust Lord cannot lead Warriors
    requests = fake_ollama([bad])
    data = client.post("/api/generate", json=GENERATE).json()
    assert data["valid"] is True and len(requests) == 1
    lord = data["units"][5]
    assert lord["attached_to_name"] == "Lokhust Destroyers"
    assert "Changed by the app: Lokhust Lord now leads Lokhust Destroyers." in data["warnings"]


def test_retry_feedback_explains_leader_direction(client, fake_ollama):
    bad = valid_necrons()
    bad["units"][5]["attached_to"] = "necron-warriors"       # Lokhust Lord cannot lead Warriors
    bad["units"][0]["is_warlord"] = False                    # ...and no Warlord: the app can't fix that
    requests = fake_ollama([bad, valid_necrons()])
    assert client.post("/api/generate", json=GENERATE).json()["valid"] is True
    feedback = requests[1]["messages"][-1]["content"]
    assert "[leader-attachment-illegal]" in feedback
    assert "LEADERS: 'attached_to' belongs on the LEADER" in feedback


def test_inventory_builds_round_trip(client, fake_ollama):
    builds = [{"count": 1, "magnetized": True, "weapons": []},
              {"count": 2, "magnetized": False, "weapons": ["Gauss destructor"]}]
    r = client.post("/api/inventory/update", json={
        "faction_id": "necrons", "unit_id": "lokhust-heavy-destroyers", "unit_name": "Lokhust Heavy Destroyers",
        "battle_ready": 0, "built": 3, "owned": 0, "builds": builds})
    assert r.status_code == 200
    unit = next(u for u in client.get("/api/units/necrons").json() if u["unit_id"] == "lokhust-heavy-destroyers")
    assert unit["builds"] == builds

    requests = fake_ollama([valid_necrons()])
    client.post("/api/generate", json={**GENERATE, "inventory_mode": "built"})
    line = next(l for l in requests[0]["messages"][1]["content"].splitlines()
                if l.startswith("- ID: lokhust-heavy-destroyers |"))
    assert "Builds (models are glued, loadout must match): 1x magnetized, 2x [Gauss destructor]" in line


def test_chapter_locked_units_are_not_offered(client, fake_ollama):
    requests = fake_ollama(["{}"] * 4)
    client.post("/api/generate", json={**GENERATE, "faction_id": "adeptus-astartes"})
    user = requests[0]["messages"][1]["content"]
    assert "- ID: intercessor-squad |" in user
    assert "- ID: marneus-calgar |" not in user
    assert "- ID: deathwatch-terminator-squad |" not in user

    calgar = next(u for u in client.get("/api/units/adeptus-astartes").json() if u["unit_id"] == "marneus-calgar")
    assert calgar["restricted_to"] == "Ultramarines"


def test_runaway_answer_is_not_echoed_back(client, fake_ollama):
    """Seen live: a 41k-character answer cut off mid-JSON was appended to every
    retry until the conversation overflowed the model's context."""
    runaway = '{"detachments": ["Awakened Dynasty"], "units": [' + '{"unit_id": "necron-warriors", "models": 10},' * 1500
    requests = fake_ollama([runaway, valid_necrons()])
    data = client.post("/api/generate", json=GENERATE).json()
    assert data["valid"] is True
    second = requests[1]["messages"]
    assert len(second) == 4  # system, user, placeholder for the broken answer, feedback
    assert second[2]["content"].startswith("[") and "omitted" in second[2]["content"]
    assert "probably cut off" in second[3]["content"]
    assert sum(len(m["content"]) for m in second) < 60000


def test_only_the_latest_attempt_is_sent_back(client, fake_ollama):
    requests = fake_ollama(["no json 1", "no json 2", "no json 3", valid_necrons()])
    client.post("/api/generate", json=GENERATE)
    assert [len(r["messages"]) for r in requests] == [2, 4, 4, 4]
    assert requests[3]["messages"][2]["content"] == "no json 3"


def test_ollama_output_is_capped(client, fake_ollama):
    requests = fake_ollama([valid_necrons()])
    client.post("/api/generate", json=GENERATE)
    assert requests[0]["options"]["num_predict"] == 4096


def test_prompt_has_the_build_checklist(client, fake_ollama):
    """Measured on real runs: 10/12 legal lists and no idle leaders, vs 8/12 without it."""
    requests = fake_ollama([valid_necrons()])
    client.post("/api/generate", json=GENERATE)
    system = requests[0]["messages"][0]["content"]
    assert "HOW TO BUILD" in system and "anti-tank" in system


def stream(client, payload):
    import json
    with client.stream("POST", "/api/generate/stream", json=payload) as r:
        assert r.status_code == 200
        return [json.loads(line) for line in r.iter_lines() if line]


def test_stream_reports_progress_then_result(client, fake_ollama):
    fake_ollama(["no json", valid_necrons()])
    events = stream(client, GENERATE)
    steps = [e["step"] for e in events]
    assert steps[0] == "start" and steps[-1] == "result"
    assert steps.count("asking") == 2 and "invalid_json" in steps and "checked" in steps
    writing = [e for e in events if e["step"] == "writing"]
    assert writing and writing[-1]["chars"] > 0
    assert events[-1]["result"]["valid"] is True


def test_stream_reports_errors(client, fake_ollama):
    fake_ollama(['model "fake:1b" not found'], status_code=404)
    events = stream(client, GENERATE)
    assert events[-1]["step"] == "error" and events[-1]["status"] == 502
    assert 'model "fake:1b" not found' in events[-1]["detail"]


def test_datasheets_for_a_list(client):
    data = client.get("/api/datasheets/necrons", params={"units": "lokhust-destroyers,overlord,nonsense"}).json()
    assert set(data) == {"lokhust-destroyers", "overlord"}
    lokhust = data["lokhust-destroyers"]
    assert lokhust["profiles"][0]["T"] == 6 and lokhust["profiles"][0]["OC"] == 2
    cannon = next(w for w in lokhust["weapons"] if w["name"] == "Gauss cannon")
    assert (cannon["range"], cannon["ap"], cannon["damage"]) == ('24"', "-2", "2")
    assert any(a["name"] == "Reanimation Protocols" for a in lokhust["abilities"])
    assert data["overlord"]["profiles"][0]["invuln_sv"] == 4


def test_data_info_names_the_app_version(client, monkeypatch):
    monkeypatch.setenv("VIBEHAMMER_VERSION", "v9.9.9")
    assert client.get("/api/data-info").json()["app"]["version"] == "v9.9.9"
