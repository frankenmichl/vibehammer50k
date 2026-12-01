"""New Recruit JSON import/export (the one list exchange format)."""
import json
from pathlib import Path

from tests.rosters import valid_necrons
from tests.test_api import GENERATE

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


def test_export_round_trips(client, fake_ollama):
    fake_ollama([valid_necrons()])
    generated = client.post("/api/generate", json=GENERATE).json()
    r = client.post("/api/export/newrecruit", json={"faction_id": "necrons", "roster": generated})
    assert r.status_code == 200
    assert r.headers["content-disposition"] == f'attachment; filename="necrons-{generated["total_points"]}pts.json"'
    exported = r.text
    assert not any(k in exported for k in ('"rules"', '"profiles"', '"description"'))
    back = client.post("/api/import/newrecruit", json={"text": exported}).json()
    assert back["points"] == generated["total_points"]
    assert back["detachments"] == ["Awakened Dynasty"]
    pairs = [(u["unit_id"], u["models"], u["points"], u["is_warlord"]) for u in back["units"]]
    assert pairs == [(u["unit_id"], u["models"], u["points"], u["is_warlord"]) for u in generated["units"]]
    overlord = back["units"][0]
    assert overlord["enhancement"] == "Enaegic Dermal Bond" and overlord["leads"] == "Necron Warriors"


def test_export_needs_a_list(client):
    r = client.post("/api/export/newrecruit", json={"faction_id": "necrons", "roster": {}})
    assert r.status_code == 400
