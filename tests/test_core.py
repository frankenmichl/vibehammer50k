"""Starred "core" units: stored with the inventory and pushed into generated lists."""
from tests.rosters import valid_necrons
from tests.test_api import GENERATE

NIGHTBRINGER = "ctan-shard-of-the-nightbringer"


def star(client, unit_id, name, core=True, **counts):
    r = client.post("/api/inventory/update", json={
        "faction_id": "necrons", "unit_id": unit_id, "unit_name": name,
        "battle_ready": counts.get("battle_ready", 0), "built": counts.get("built", 0),
        "owned": counts.get("owned", 0), "core": core})
    assert r.status_code == 200


def with_nightbringer():
    roster = valid_necrons()
    roster["units"] = [u for u in roster["units"] if u["unit_id"] != "monolith"]  # -420
    roster["units"].append({"unit_id": NIGHTBRINGER, "models": 1})  # +360 -> 1920
    return roster


def unit(client, unit_id):
    return next(u for u in client.get("/api/units/necrons").json() if u["unit_id"] == unit_id)


def test_star_round_trip_without_models(client):
    star(client, NIGHTBRINGER, "C’tan Shard of the Nightbringer")
    assert unit(client, NIGHTBRINGER)["core"] is True
    star(client, NIGHTBRINGER, "C’tan Shard of the Nightbringer", core=False)
    assert unit(client, NIGHTBRINGER)["core"] is False


def test_core_is_in_the_prompt(client, fake_ollama):
    star(client, NIGHTBRINGER, "C’tan Shard of the Nightbringer")
    requests = fake_ollama([with_nightbringer()])
    data = client.post("/api/generate", json=GENERATE).json()
    system, user = requests[0]["messages"][0]["content"], requests[0]["messages"][1]["content"]
    assert "PLAYER'S CORE" in system and NIGHTBRINGER in system
    assert any("★ PLAYER CORE" in l and NIGHTBRINGER in l for l in user.splitlines())
    assert data["valid"] is True and len(requests) == 1
    assert next(u for u in data["units"] if u["unit_id"] == NIGHTBRINGER)["core"] is True
    assert not any("Core unit" in w for w in data["warnings"])


def test_legal_list_without_core_gets_one_retry(client, fake_ollama):
    star(client, NIGHTBRINGER, "C’tan Shard of the Nightbringer")
    requests = fake_ollama([valid_necrons(), with_nightbringer()])
    data = client.post("/api/generate", json=GENERATE).json()
    assert len(requests) == 2
    assert "leaves out the player's core units" in requests[1]["messages"][-1]["content"]
    assert data["valid"] is True and data["attempts"] == 2
    assert any(u["unit_id"] == NIGHTBRINGER for u in data["units"])


def test_model_ignoring_core_twice_keeps_the_legal_list(client, fake_ollama):
    star(client, NIGHTBRINGER, "C’tan Shard of the Nightbringer")
    requests = fake_ollama([valid_necrons(), valid_necrons(), valid_necrons()])
    data = client.post("/api/generate", json=GENERATE).json()
    assert len(requests) == 2  # only one extra round trip for the core
    assert data["valid"] is True and data["attempts"] == 2
    assert "Core unit C’tan Shard of the Nightbringer is not in the list." in data["warnings"]


def test_core_unit_not_built_is_reported_in_built_mode(client, fake_ollama):
    star(client, NIGHTBRINGER, "C’tan Shard of the Nightbringer", owned=1)  # still on the sprue
    star(client, "necron-warriors", "Necron Warriors", core=False, built=20)
    fake_ollama(["{}"] * 4)
    data = client.post("/api/generate", json={**GENERATE, "inventory_mode": "built"}).json()
    assert "Core unit C’tan Shard of the Nightbringer can't be used in 'built' mode: not enough models." in data["warnings"]

    requests = fake_ollama(["{}"] * 4)
    data = client.post("/api/generate", json={**GENERATE, "inventory_mode": "owned"}).json()
    assert not any("can't be used" in w for w in data["warnings"])
    assert NIGHTBRINGER in requests[0]["messages"][0]["content"]
