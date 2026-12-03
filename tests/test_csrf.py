"""Requests that change data need the app's header, so other web pages can't
send them through the player's browser (a hidden form restoring a backup)."""
from fastapi.testclient import TestClient

from app import app


def test_changes_without_the_header_are_refused():
    browser_form = TestClient(app)          # what a form on another site can send
    for method, path in [("POST", "/api/restore"), ("POST", "/api/backups/x.json/restore"),
                         ("POST", "/api/inventory/update"), ("DELETE", "/api/lists/abc")]:
        r = browser_form.request(method, path, content=b"{}", headers={"Content-Type": "text/plain"})
        assert r.status_code == 403, path


def test_reading_needs_no_header():
    assert TestClient(app).get("/api/factions").status_code == 200


def test_the_app_header_passes(client):
    assert client.post("/api/validate", json={"faction_id": "necrons", "roster": {}}).status_code != 403


def test_restore_refuses_huge_files(client, monkeypatch):
    import app as app_module
    monkeypatch.setattr(app_module, "MAX_BACKUP_BYTES", 100)
    assert client.post("/api/restore", content=b"{" + b" " * 200 + b"}").status_code == 413
