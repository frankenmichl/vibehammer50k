"""Generated lists are kept: history per army, keep (★) and name, part of backups."""
import json

import saved_lists
from tests.rosters import valid_necrons
from tests.test_api import GENERATE


def generate(client, fake_ollama, reply=None, **extra):
    fake_ollama([reply if reply is not None else valid_necrons()])
    return client.post("/api/generate", json={**GENERATE, **extra}).json()


def test_every_generated_list_is_kept(client, fake_ollama):
    data = generate(client, fake_ollama)
    assert data["saved_id"]
    summary = client.get("/api/lists", params={"faction_id": "necrons"}).json()
    assert len(summary) == 1
    s = summary[0]
    assert s["id"] == data["saved_id"] and s["valid"] and s["points"] == data["total_points"]
    assert s["opponent_faction"] == "orks" and s["detachments"] == ["Awakened Dynasty"] and not s["pinned"]
    full = client.get(f"/api/lists/{data['saved_id']}").json()
    assert full["result"]["units"][0]["unit_id"] == "overlord"
    assert full["model"] == "fake:1b" and full["inventory_mode"] == "shopping"
    assert "ollama_url" not in full
    assert client.get("/api/lists", params={"faction_id": "orks"}).json() == []


def test_streamed_lists_are_kept_too(client, fake_ollama):
    fake_ollama([valid_necrons()])
    with client.stream("POST", "/api/generate/stream", json=GENERATE) as r:
        events = [json.loads(line) for line in r.iter_lines() if line]
    saved_id = events[-1]["result"]["saved_id"]
    assert saved_id and client.get(f"/api/lists/{saved_id}").status_code == 200


def test_empty_results_are_not_kept(client, fake_ollama):
    data = generate(client, fake_ollama, reply="{}")
    assert data["saved_id"] is None and client.get("/api/lists").json() == []


def test_keep_name_and_explanation(client, fake_ollama):
    list_id = generate(client, fake_ollama)["saved_id"]
    r = client.patch(f"/api/lists/{list_id}", json={"pinned": True, "name": "Tournament, December"})
    assert r.json()["pinned"] and r.json()["name"] == "Tournament, December"
    explanation = {"detachment": "Solid", "units": [], "strengths": ["Tough"], "weaknesses": []}
    assert client.patch(f"/api/lists/{list_id}", json={"explanation": explanation}).json()["explained"]
    assert client.get(f"/api/lists/{list_id}").json()["explanation"]["strengths"] == ["Tough"]
    assert client.get(f"/api/lists/{list_id}").json()["name"] == "Tournament, December"


def test_history_is_pruned_but_kept_lists_stay(client):
    result = {"units": [{"unit_id": "overlord"}], "total_points": 100, "valid": True}
    first = saved_lists.save_list({"faction_id": "necrons"}, result)
    saved_lists.update_list(first, {"pinned": True})
    for _ in range(saved_lists.HISTORY_PER_ARMY + 5):
        saved_lists.save_list({"faction_id": "necrons"}, result)
    saved_lists.save_list({"faction_id": "orks"}, result)
    necrons = saved_lists.list_lists("necrons")
    assert len(necrons) == saved_lists.HISTORY_PER_ARMY + 1
    assert necrons[0]["id"] == first                     # kept lists come first
    assert len(saved_lists.list_lists("orks")) == 1


def test_delete(client, fake_ollama):
    list_id = generate(client, fake_ollama)["saved_id"]
    assert client.delete(f"/api/lists/{list_id}").status_code == 200
    assert client.get(f"/api/lists/{list_id}").status_code == 404
    assert client.delete(f"/api/lists/{list_id}").status_code == 404
    assert client.patch(f"/api/lists/{list_id}", json={"pinned": True}).status_code == 404


def test_saved_lists_are_backed_up(client, fake_ollama):
    list_id = generate(client, fake_ollama)["saved_id"]
    saved = client.get("/api/backup").json()
    assert saved["saved_lists"]["lists"][0]["id"] == list_id
    client.delete(f"/api/lists/{list_id}")
    assert client.post("/api/restore", json=saved).json()["restored"]["lists"] == 1
    assert client.get(f"/api/lists/{list_id}").status_code == 200
    # a backup made before lists were kept leaves the current lists alone
    old = {k: v for k, v in saved.items() if k != "saved_lists"}
    client.post("/api/restore", json=old)
    assert client.get(f"/api/lists/{list_id}").status_code == 200


def test_deleting_an_own_army_deletes_its_lists(client, fake_ollama):
    own = client.post("/api/custom-factions", json={"name": "Szarekhan Dynasty", "base": "necrons"}).json()["id"]
    generate(client, fake_ollama, faction_id=own)
    assert len(client.get("/api/lists", params={"faction_id": own}).json()) == 1
    client.delete(f"/api/custom-factions/{own}")
    assert client.get("/api/lists", params={"faction_id": own}).json() == []
