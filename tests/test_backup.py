"""Backups: download/restore, automatic daily snapshots, undo of a restore."""
import json
from datetime import datetime

import backup


def add_overlord(client, battle_ready=1):
    client.post("/api/inventory/update", json={"faction_id": "necrons", "unit_id": "overlord",
                                                "unit_name": "Overlord", "battle_ready": battle_ready,
                                                "built": 0, "owned": 0})


def overlord(client):
    return next(u for u in client.get("/api/units/necrons").json() if u["unit_id"] == "overlord")["battle_ready"]


def test_backup_round_trip(client):
    add_overlord(client, 3)
    client.put("/api/notebook/necrons", json={"scheme": "Gold #c9a227"})
    client.post("/api/custom-factions", json={"name": "Flesh Tearers", "base": "blood-angels"})
    r = client.get("/api/backup")
    assert r.status_code == 200
    assert r.headers["content-disposition"].startswith('attachment; filename="vibehammer-backup-')
    saved = r.json()
    assert saved["app"] == "vibehammer50k" and saved["format"] == 1
    assert "custom-flesh-tearers" in saved["inventory"]["custom_factions"]

    add_overlord(client, 0)                                   # oops
    client.put("/api/notebook/necrons", json={"scheme": ""})
    restored = client.post("/api/restore", json=saved).json()["restored"]
    assert restored["models"] == 3 and restored["own_armies"] == 1 and restored["notebooks"] == 1
    assert overlord(client) == 3
    assert client.get("/api/notebook/necrons").json()["scheme"] == "Gold #c9a227"


def test_a_restore_can_be_undone(client):
    add_overlord(client, 5)
    empty = {"app": "vibehammer50k", "format": 1, "inventory": {"factions": {}}, "meta_guides": None}
    client.post("/api/restore", json=empty)
    assert overlord(client) == 0
    snaps = client.get("/api/backups").json()["snapshots"]
    before = next(s for s in snaps if s["before_restore"] and s["kind"] == "inventory")
    assert client.post(f"/api/backups/{before['name']}/restore").status_code == 200
    assert overlord(client) == 5


def test_first_change_of_the_day_keeps_the_old_state(client, data_files):
    add_overlord(client, 1)          # first write: nothing to keep yet
    add_overlord(client, 2)          # keeps the state with 1
    add_overlord(client, 3)          # same day: the snapshot stays at 1
    snap = data_files["inventory"].parent / "backups" / f"inventory-{datetime.now():%Y-%m-%d}.json"
    kept = json.loads(snap.read_text())
    assert kept["factions"]["necrons"]["units"][0]["models"]["battle_ready"] == 1
    listed = client.get("/api/backups").json()
    assert listed["current"]["models"] == 3 and listed["snapshots"][0]["name"] == snap.name
    assert client.get(f"/api/backups/{snap.name}").json() == kept


def test_old_snapshots_are_pruned(client, data_files, monkeypatch):
    folder = data_files["inventory"].parent / "backups"
    folder.mkdir()
    for day in range(1, 29):
        (folder / f"inventory-2026-10-{day:02d}.json").write_text("{}")
        (folder / f"inventory-2026-11-{day:02d}.json").write_text("{}")
    add_overlord(client, 1)
    add_overlord(client, 2)                                   # creates today's snapshot, then prunes
    daily = sorted(p.name for p in folder.glob("inventory-*.json"))
    assert len(daily) == backup.SNAPSHOTS_KEPT and daily[0] == "inventory-2026-10-28.json"  # 28 Nov days + today + Oct 28


def test_bad_backups_are_rejected(client):
    add_overlord(client, 2)
    cases = [
        ({"hello": "world"}, "not a Vibehammer backup"),
        ({"app": "vibehammer50k", "format": 99, "inventory": {"factions": {}}}, "newer version"),
        ({"app": "vibehammer50k", "format": 1, "inventory": {"factions": {"necrons": {"units": "x"}}}}, "damaged"),
        ({"app": "vibehammer50k", "format": 1, "inventory": []}, "damaged"),
    ]
    for body, message in cases:
        r = client.post("/api/restore", json=body)
        assert r.status_code == 400 and message in r.json()["detail"]
    assert overlord(client) == 2                              # nothing was touched
    r = client.post("/api/restore", content=b"not json", headers={"content-type": "application/json"})
    assert r.status_code == 400


def test_snapshot_names_cannot_escape_the_backup_folder(client):
    for name in ("../inventory.json", "..%2Finventory.json", "inventory-2026-12-02.json"):
        assert client.get(f"/api/backups/{name}").status_code == 404
        assert client.post(f"/api/backups/{name}/restore").status_code in (404, 405)


def test_meta_edits_are_backed_up_too(client):
    client.post("/api/meta/necrons", json={"preferred_detachments": ["Awakened Dynasty (3 DP)"],
                                           "core_combos": [], "avoid_units": []})
    saved = client.get("/api/backup").json()
    assert saved["meta_guides"]["necrons"]["preferred_detachments"] == ["Awakened Dynasty (3 DP)"]


def test_cli_export_restore_list(client, tmp_path, capsys):
    add_overlord(client, 4)
    out = tmp_path / "cli-backup.json"
    assert backup.main(["export", "-o", str(out)]) == 0
    assert json.loads(out.read_text())["inventory"]["factions"]["necrons"]["units"][0]["models"]["battle_ready"] == 4

    assert backup.main(["export"]) == 0
    assert json.loads(capsys.readouterr().out)["app"] == "vibehammer50k"

    add_overlord(client, 0)
    assert backup.main(["restore", str(out)]) == 0
    assert overlord(client) == 4
    assert "Restored: 4 models" in capsys.readouterr().err

    assert backup.main(["list"]) == 0
    assert "before a restore" in capsys.readouterr().out

    bad = tmp_path / "bad.json"
    bad.write_text('{"hello": 1}')
    assert backup.main(["restore", str(bad)]) == 1
    assert "not a Vibehammer backup" in capsys.readouterr().err
    assert overlord(client) == 4


def test_backups_never_contain_api_keys(client, monkeypatch, capsys):
    """Keys live only in the server's environment. If that ever changes (e.g.
    per-user keys), this test fails and backups must redact them."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-SECRET-guard")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-SECRET-guard")
    add_overlord(client, 1)
    client.put("/api/notebook/necrons", json={"notes": "nothing secret here"})
    assert "SECRET-guard" not in client.get("/api/backup").text
    backup.main(["export"])
    assert "SECRET-guard" not in capsys.readouterr().out
