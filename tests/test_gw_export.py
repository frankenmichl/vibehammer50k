"""The list laid out like the GW app's export, for entering it by hand."""
from pathlib import Path

from list_import import _join_wrapped, import_list

APP_EXPORT = (Path(__file__).parent / "fixtures" / "gw_necrons_de_attached.txt").read_text()


def roster_from_app_export(client):
    """The user's real (valid) export, through our import and rules check."""
    from tests.test_editor import check
    data = import_list(APP_EXPORT)
    ids = {u["name"]: u["unit_id"] for u in data["units"]}
    roster = {"detachments": data["detachments"], "units": [
        {"unit_id": u["unit_id"], "models": u["models"], "is_warlord": u["is_warlord"],
         "attached_to": ids.get(u["leads"]) if u["leads"] else None} for u in data["units"]]}
    return check(client, roster, force_disposition=data["force_disposition"])


def test_matches_the_apps_own_export(client):
    """Round trip: the app's export -> our list -> our layout == the app's layout.
    Only the wargear choices differ (the list carries no per-model wargear counts)."""
    result = roster_from_app_export(client)
    out = client.post("/api/export/gw", json={"faction_id": "necrons", "roster": result,
                                              "language": "de", "name": "Test"}).json()
    app = [line.rstrip() for line in _join_wrapped(APP_EXPORT.splitlines()) if not line.startswith("Exportiert")]
    ours = [line.rstrip() for line in out["text"].splitlines()]
    wargear_choices = {"     ◦ 2x Plasmacyte", "     ◦ 2x Particle beamer", "     ◦ 3x Shadowloom",
                       "     ◦ 1x Twin tesla carbine", "     ◦ 3x Twin gauss blaster", ""}
    assert [l for l in app if l not in wargear_choices] == [l for l in ours if l not in wargear_choices]


def test_sections_and_order(client):
    result = roster_from_app_export(client)
    out = client.post("/api/export/gw", json={"faction_id": "necrons", "roster": result}).json()
    assert [s["title"] for s in out["sections"]] == ["ATTACHED UNITS", "CHARACTERS", "OTHER DATASHEETS"]
    attached = out["sections"][0]["groups"]
    # by bodyguard: battleline first, then by name; the leader before its bodyguard
    assert [[u["title"].split(" (")[0] for u in g["units"]] for g in attached] == [
        ["Orikan the Diviner", "Immortals"], ["Lokhust Lord", "Lokhust Destroyers"],
        ["Skorpekh Lord", "Skorpekh Destroyers"]]
    assert attached[0]["units"][0]["lines"][0] == "• Attached as: Support (Character)"
    assert attached[1]["units"][0]["lines"][0] == "• Attached as: Leader (Character)"
    characters = [u["title"] for u in out["sections"][1]["groups"][0]["units"]]
    assert characters == sorted(characters, key=lambda t: t.replace("’", "'").casefold())
    assert out["header"][-1] == "Strike Force (2,000 points)" and out["header"][-2] == "Purge the Foe"


def test_needs_a_list(client):
    assert client.post("/api/export/gw", json={"faction_id": "necrons", "roster": {}}).status_code == 400


def test_languages(client):
    langs = client.get("/api/export/gw/languages").json()
    assert {"code": "en", "name": "English"} in langs and {"code": "de", "name": "German"} in langs
