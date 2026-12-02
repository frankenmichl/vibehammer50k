"""Unknown terms in shared lists are logged for reporting."""
from pathlib import Path
from urllib.parse import parse_qs, urlparse

GERMAN = (Path(__file__).parent / "fixtures" / "gw_necrons_de_attached.txt").read_text()
UNKNOWN = GERMAN.replace("Lösche den Feind aus", "Erobern und halten").replace("CHARAKTERMODELLE", "CHARAKTERE")


def test_clean_imports_and_chatty_messages_are_not_logged(client):
    assert client.post("/api/import/list", json={"text": GERMAN}).json()["logged"] is False
    assert client.post("/api/import/list", json={"text": "bringing boyz lol"}).json()["logged"] is False
    assert client.get("/api/import-problems").json()["count"] == 0


def test_unknown_terms_are_logged_with_the_original_text(client):
    data = client.post("/api/import/list", json={"text": UNKNOWN}).json()
    assert data["recognized"] and data["logged"]
    kinds = {(p["kind"], p["text"]) for p in data["problems"]}
    assert ("section", "CHARAKTERE") in kinds and ("detachment or disposition", "Erobern und halten") in kinds
    listed = client.get("/api/import-problems").json()
    assert listed["count"] == 1 and listed["entries"][0]["language"] == "de"
    assert "text" not in listed["entries"][0]                      # the list text stays in the file
    log = client.get("/api/import-problems/download").text
    assert "Erobern und halten" in log and "Orikan the Diviner" in log


def test_issue_link_is_prefilled(client):
    client.post("/api/import/list", json={"text": UNKNOWN})
    url = client.get("/api/import-problems").json()["issue_url"]
    assert url.startswith("https://github.com/frankenmichl/vibehammer50k/issues/new?")
    q = parse_qs(urlparse(url).query)
    assert "2 unknown terms (de)" in q["title"][0]
    assert 'section: "CHARAKTERE"' in q["body"][0] and "Please attach the log" in q["body"][0]
    assert "Orikan" not in q["body"][0]                            # no list text in the public issue


def test_a_new_language_is_reported(client):
    """An export in a language without a pack: its headings show up as unknown."""
    text = "Mes Nécrons (1 000 pts)\n\nNecrons\n\nPERSONNAGES\n\nOverlord (85 pts)\n  • 1x Voidscythe\n"
    data = client.post("/api/import/list", json={"text": text}).json()
    assert data["logged"]
    assert {"kind": "section", "text": "PERSONNAGES"} in data["problems"] or data["problems"][0]["kind"] == "format"


def test_clear(client):
    client.post("/api/import/list", json={"text": UNKNOWN})
    client.delete("/api/import-problems")
    assert client.get("/api/import-problems").json()["count"] == 0
    assert client.get("/api/import-problems/download").status_code == 404


def test_unknown_battle_size_is_reported(client):
    text = GERMAN.replace("Einsatzverband (2.000 Punkte)", "Vorstoß (1.000 Punkte)")
    data = client.post("/api/import/list", json={"text": text}).json()
    assert {"kind": "battle size", "text": "Vorstoß"} in data["problems"] and data["logged"]
    # the title line "Test (1.960 Punkte)" is not mistaken for one
    assert not any(p["text"] == "Test" for p in data["problems"])
