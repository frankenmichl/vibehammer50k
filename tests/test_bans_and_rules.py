"""🚫 banned units and the player's own rules for an army."""
from tests.rosters import valid_necrons
from tests.test_api import GENERATE


def ban(client, unit_id, name, banned=True, **extra):
    r = client.post("/api/inventory/update", json={"faction_id": "necrons", "unit_id": unit_id, "unit_name": name,
                                                    "battle_ready": 0, "built": 0, "owned": 0, "banned": banned,
                                                    **extra})
    assert r.status_code == 200


def test_banned_units_never_reach_the_model(client, fake_ollama):
    ban(client, "flayed-ones", "Flayed Ones")
    unit = next(u for u in client.get("/api/units/necrons").json() if u["unit_id"] == "flayed-ones")
    assert unit["banned"] is True
    requests = fake_ollama([valid_necrons()])
    client.post("/api/generate", json=GENERATE)                       # shopping mode: everything else is offered
    user = requests[0]["messages"][1]["content"]
    assert "ID: flayed-ones" not in user and "ID: necron-warriors" in user


def test_ban_and_star_exclude_each_other(client):
    ban(client, "monolith", "Monolith", core=True)                    # both set: the ban wins
    unit = next(u for u in client.get("/api/units/necrons").json() if u["unit_id"] == "monolith")
    assert unit["banned"] and not unit["core"]
    ban(client, "monolith", "Monolith", banned=False)
    unit = next(u for u in client.get("/api/units/necrons").json() if u["unit_id"] == "monolith")
    assert not unit["banned"]


def test_banned_units_stay_available_in_the_editor(client):
    ban(client, "flayed-ones", "Flayed Ones")
    assert "flayed-ones" in client.get("/api/editor-options/necrons").json()["units"]


def test_player_rules_always_reach_the_model(client, fake_ollama):
    rules = "Never take Flayed Ones. We play with Legends units."
    client.put("/api/notebook/necrons", json={"ai_rules": rules})
    requests = fake_ollama([valid_necrons()])
    roster = client.post("/api/generate", json=GENERATE).json()
    system = requests[0]["messages"][0]["content"]
    assert "PLAYER'S RULES FOR THIS ARMY" in system and rules in system
    requests = fake_ollama(['{"detachment": "", "units": [], "strengths": [], "weaknesses": []}'])
    client.post("/api/explain", json={"faction_id": "necrons", "opponent_faction": "orks",
                                      "ollama_url": GENERATE["ollama_url"], "model": "fake:1b", "roster": roster})
    assert rules in requests[0]["messages"][1]["content"]


def test_no_rules_no_block(client, fake_ollama):
    requests = fake_ollama([valid_necrons()])
    client.post("/api/generate", json=GENERATE)
    assert "PLAYER'S RULES" not in requests[0]["messages"][0]["content"]


def test_player_rules_can_be_switched_off_for_generation(client, fake_ollama):
    client.put("/api/notebook/necrons", json={"ai_rules": "Never take Flayed Ones."})
    requests = fake_ollama([valid_necrons()])
    client.post("/api/generate", json={**GENERATE, "use_player_rules": False})
    assert "PLAYER'S RULES" not in requests[0]["messages"][0]["content"]
