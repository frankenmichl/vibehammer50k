"""Legal-but-weak lists get one improvement round (idle leaders)."""
from tests.rosters import valid_necrons
from tests.test_api import GENERATE


def lonely_lord():
    roster = valid_necrons()
    lord = next(u for u in roster["units"] if u["unit_id"] == "lokhust-lord")
    lord.pop("attached_to")  # Lokhust Destroyers are right there without a leader
    return roster


def test_idle_leader_gets_one_improvement_round(client, fake_ollama):
    requests = fake_ollama([lonely_lord(), valid_necrons()])
    data = client.post("/api/generate", json=GENERATE).json()
    assert len(requests) == 2
    feedback = requests[1]["messages"][-1]["content"]
    assert "Lokhust Lord leads no unit, although Lokhust Destroyers is in the list without a leader" in feedback
    assert data["valid"] is True
    assert not any("leads no unit" in w for w in data["warnings"])


def test_idle_leader_still_there_is_a_warning(client, fake_ollama):
    requests = fake_ollama([lonely_lord(), lonely_lord(), lonely_lord()])
    data = client.post("/api/generate", json=GENERATE).json()
    assert len(requests) == 2  # only one improvement round
    assert data["valid"] is True
    assert "Lokhust Lord leads no unit, but could lead Lokhust Destroyers." in data["warnings"]


def test_worse_second_answer_keeps_the_first(client, fake_ollama):
    worse = lonely_lord()
    tech = next(u for u in worse["units"] if u["unit_id"] == "technomancer")
    tech.pop("attached_to")  # now two idle leaders
    fake_ollama([lonely_lord(), worse])
    data = client.post("/api/generate", json=GENERATE).json()
    assert data["attempts"] == 1
    assert sum("leads no unit" in w for w in data["warnings"]) == 1


def test_result_carries_app_facts(client, fake_ollama):
    from tests.test_core import star
    star(client, "monolith", "Monolith", battle_ready=1)
    star(client, "necron-warriors", "Necron Warriors", core=False, battle_ready=20, built=10)
    roster = valid_necrons()
    fake_ollama([roster])
    data = client.post("/api/generate", json=GENERATE).json()
    assert data["valid"] is True
    units = data["units"]
    # Collection status per copy: 20 painted Warriors, then 10 built, then none left.
    warriors = [u for u in units if u["unit_id"] == "necron-warriors"]
    assert [u["stock"] for u in warriors] == ["painted", "partial", "buy"]  # 20 painted, 10 of 20 built, none
    assert next(u for u in units if u["unit_id"] == "monolith")["stock"] == "painted"
    s = data["summary"]
    assert s["units"] == len(units) and s["core"] == 1
    assert s["core"] + s["auto"] + s["meta"] + s["other"] == s["units"]


def test_meta_ranks_are_the_true_ranks(client, fake_ollama):
    import meta
    m = meta.get_faction_meta("necrons")
    ranking = next(l for l in m["core_combos"] if l.startswith("Most-taken")).split(": ", 1)[1].split(", ")
    fake_ollama([valid_necrons()])
    data = client.post("/api/generate", json=GENERATE).json()
    for u in data["units"]:
        expected = ranking.index(u["name"]) + 1 if u["name"] in ranking else None
        assert u["meta_rank"] == expected, u["name"]


def test_build_prompt_asks_for_no_reasons(client, fake_ollama):
    requests = fake_ollama([valid_necrons()])
    client.post("/api/generate", json=GENERATE)
    assert '"why"' not in requests[0]["messages"][0]["content"]


def test_explain_after_the_fact(client, fake_ollama):
    fake_ollama([valid_necrons()])
    roster = client.post("/api/generate", json=GENERATE).json()
    reply = {"detachment": "Awakened Dynasty keeps the Warriors on objectives.",
             "units": [{"index": 0, "why": "Warlord buffing the Warriors."}, {"index": 99, "why": "bogus"},
                       {"index": "1", "why": "Holds the middle."}],
             "strengths": ["Durable"], "weaknesses": ["Little anti-tank"]}
    requests = fake_ollama(["Sure!\n```json\n" + __import__("json").dumps(reply) + "\n```"])
    data = client.post("/api/explain", json={**{k: GENERATE[k] for k in ("ollama_url", "model", "faction_id",
                                                                       "opponent_faction")}, "roster": roster}).json()
    assert data["detachment"].startswith("Awakened Dynasty")
    assert data["units"] == [{"index": 0, "why": "Warlord buffing the Warriors."}, {"index": 1, "why": "Holds the middle."}]
    assert data["weaknesses"] == ["Little anti-tank"]
    prompt = requests[0]["messages"][1]["content"]
    assert "0. 1x Overlord" in prompt and "Warlord" in prompt and "leads Necron Warriors" in prompt
    assert "Opponent: orks" in prompt


def test_explain_falls_back_to_plain_text(client, fake_ollama):
    fake_ollama(["This list is solid but slow."])
    roster = {"units": [{"name": "Overlord", "models": 1, "points": 85}], "detachments": []}
    data = client.post("/api/explain", json={"faction_id": "necrons", "opponent_faction": "orks",
                                              "ollama_url": GENERATE["ollama_url"], "model": "fake:1b",
                                              "roster": roster}).json()
    assert data["text"] == "This list is solid but slow."


def test_explain_needs_a_list(client):
    r = client.post("/api/explain", json={"faction_id": "necrons", "opponent_faction": "orks", "roster": {}})
    assert r.status_code == 400
