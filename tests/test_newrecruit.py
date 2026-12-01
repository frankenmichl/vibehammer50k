"""Reading New Recruit JSON exports (e.g. an opponent's list)."""
from pathlib import Path

# A real New Recruit export with all rules text (rules/profiles/descriptions) stripped.
FIXTURE = (Path(__file__).parent / "fixtures" / "newrecruit_necrons.json").read_text()


def test_import_real_export(client):
    r = client.post("/api/import/newrecruit", json={"text": FIXTURE})
    assert r.status_code == 200
    data = r.json()
    assert data["faction_id"] == "necrons"
    assert data["detachments"] == ["Cursed Legion", "Skyshroud Spearhead"]
    assert data["points"] == 1930 and data["unresolved"] == []
    names = [u["name"] for u in data["units"]]
    assert "C'tan Shard of the Nightbringer" in names and len(names) == 12
    assert data["summary"].startswith("Destroyer Cult: necrons, Cursed Legion + Skyshroud Spearhead, 1930 pts")
    assert "- 6x Ophydian Destroyers" in data["summary"]


def test_import_rejects_other_input(client):
    r = client.post("/api/import/newrecruit", json={"text": "1x Overlord, 20x Warriors"})
    assert r.status_code == 400 and "New Recruit JSON" in r.json()["detail"]
