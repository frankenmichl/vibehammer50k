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


GW_TEXT = (Path(__file__).parent / "fixtures" / "gw_orks.txt").read_text()


def test_pasted_gw_app_text(client):
    data = client.post("/api/import/list", json={"text": GW_TEXT}).json()
    assert data["recognized"] is True and data["format"] == "GW app"
    assert data["faction_id"] == "orks" and data["detachments"] == ["War Horde"]
    assert data["points"] == 1990                     # what the list says
    names = [u["name"] for u in data["units"]]
    assert names == ["Warboss", "Boyz", "Meganobz", "Battlewagon"]
    assert data["units"][0]["is_warlord"] and data["unresolved"] == []
    assert "- 20x Boyz" in data["summary"] and "Warboss (Warlord)" in data["summary"]


def test_new_recruit_json_through_the_same_endpoint(client):
    data = client.post("/api/import/list", json={"text": FIXTURE}).json()
    assert data["recognized"] and data["format"] == "New Recruit" and data["faction_id"] == "necrons"


def test_chatty_text_is_not_an_error(client):
    r = client.post("/api/import/list", json={"text": "bringing 30 boyz, a warboss and two wagons lol"})
    assert r.status_code == 200
    assert r.json()["recognized"] is False
    assert client.post("/api/import/list", json={"text": "   "}).json()["recognized"] is False


GW_GERMAN = (Path(__file__).parent / "fixtures" / "gw_necrons_de.txt").read_text()


def test_german_gw_app_export(client):
    """A real export from the German GW app (labels in German, names in English)."""
    data = client.post("/api/import/list", json={"text": GW_GERMAN}).json()
    assert data["recognized"] and data["format"] == "GW app"
    assert data["faction_id"] == "necrons" and data["detachments"] == ["Awakened Dynasty"]
    assert data["battle_size"] == "strike-force" and data["points"] == 2380 and data["points_limit"] == 2000
    assert len(data["units"]) == 17 and data["unresolved"] == []
    skorpekh = next(u for u in data["units"] if u["name"] == "Skorpekh Destroyers")
    assert skorpekh["models"] == 6 and "Plasmacyte" in skorpekh["wargear"]


def test_guesses_are_not_shown_as_facts(client):
    """The export has no Warlord and an unattached Geomancer: wh40kdc guesses both."""
    data = client.post("/api/import/list", json={"text": GW_GERMAN}).json()
    assert not any(u["is_warlord"] for u in data["units"]) and data["warlord_given"] is False
    assert "(no Warlord chosen in the list)" in data["summary"]
    assert "Geomancer (probably leads Immortals)" in data["summary"]
    english = client.post("/api/import/list", json={"text": GW_TEXT}).json()
    assert english["units"][0]["is_warlord"] and "Warboss (Warlord)" in english["summary"]


def test_the_apps_own_errors_are_dropped():
    from list_import import from_german_gw
    text = from_german_gw(GW_GERMAN)
    assert "FEHLER" not in text and "KRIEGSHERR" not in text
    assert "CHARACTERS" in text and "Strike Force (2.000 Points)" in text and "(360 pts)" in text


GW_GERMAN_ATTACHED = (Path(__file__).parent / "fixtures" / "gw_necrons_de_attached.txt").read_text()


def test_german_export_with_attached_units_two_detachments_and_a_disposition(client):
    data = client.post("/api/import/list", json={"text": GW_GERMAN_ATTACHED}).json()
    assert data["recognized"]
    # "Cursed Legion und Sonnenfinsternis-" / "Speerspitze (3 Kontingentspunkte)"
    assert data["detachments"] == ["Cursed Legion", "Skyshroud Spearhead"] and data["unresolved_detachments"] == []
    assert data["force_disposition"] == "purge-the-foe"
    units = {u["name"]: u for u in data["units"]}
    assert units["Immortals"]["models"] == 10                        # "Angeschlossen als" is not a model
    assert units["Orikan the Diviner"]["leads"] == "Immortals" and not units["Orikan the Diviner"]["leads_guessed"]
    assert units["Lokhust Lord"]["leads"] == "Lokhust Destroyers"
    assert units["Imotekh the Stormlord"]["is_warlord"]


def test_a_list_the_gw_app_calls_valid_is_legal_here_too(client):
    """Agreement check: the GW app accepted this list, so must our rules check."""
    data = client.post("/api/import/list", json={"text": GW_GERMAN_ATTACHED}).json()
    from tests.test_editor import check
    ids = {u["name"]: u["unit_id"] for u in data["units"]}
    roster = {"detachments": data["detachments"], "units": [
        {"unit_id": u["unit_id"], "models": u["models"], "is_warlord": u["is_warlord"],
         "attached_to": ids.get(u["leads"]) if u["leads"] else None} for u in data["units"]]}
    result = check(client, roster, force_disposition=data["force_disposition"])
    assert result["valid"], result["errors"]
    assert result["total_points"] == 1960
