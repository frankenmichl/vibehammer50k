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
