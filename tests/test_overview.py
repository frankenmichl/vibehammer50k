"""The overview of all of the player's armies."""
from tests.rosters import valid_necrons
from tests.test_api import GENERATE


def add(client, faction, unit_id, name, **counts):
    client.post("/api/inventory/update", json={"faction_id": faction, "unit_id": unit_id, "unit_name": name,
                                                "battle_ready": 0, "built": 0, "owned": 0, **counts})


def test_empty_overview(client):
    data = client.get("/api/overview").json()
    assert data == {"armies": [], "totals": {"models": 0, "battle_ready": 0, "built": 0, "owned": 0,
                                             "lists": 0, "armies": 0}}


def test_armies_with_progress_lists_and_scheme(client, fake_ollama):
    add(client, "necrons", "necron-warriors", "Necron Warriors", battle_ready=10, built=5, owned=5, core=True)
    client.put("/api/notebook/necrons", json={"scheme": "## Armour\n- Leadbelcher #8a8d8f, Nuln Oil"})
    fake_ollama([valid_necrons()])
    client.post("/api/generate", json=GENERATE)
    ft = client.post("/api/custom-factions", json={"name": "Flesh Tearers", "base": "blood-angels"}).json()["id"]

    data = client.get("/api/overview").json()
    armies = {a["id"]: a for a in data["armies"]}
    necrons = armies["necrons"]
    assert (necrons["models"], necrons["battle_ready"], necrons["built"], necrons["owned"]) == (20, 10, 5, 5)
    assert necrons["core"] == 1 and necrons["lists"] == 1 and necrons["last_list"]
    assert necrons["scheme"] == "Armour"                       # first non-empty line, markup stripped
    assert armies[ft]["base_name"] == "Blood Angels" and armies[ft]["models"] == 0   # own armies always show
    assert data["totals"]["models"] == 20 and data["totals"]["armies"] == 2


def test_most_recently_used_first(client):
    add(client, "necrons", "overlord", "Overlord", battle_ready=1)
    add(client, "orks", "boyz", "Boyz", battle_ready=10)
    assert client.get("/api/overview").json()["armies"][0]["id"] == "orks"
    add(client, "necrons", "overlord", "Overlord", battle_ready=2)
    assert client.get("/api/overview").json()["armies"][0]["id"] == "necrons"


def test_scheme_teaser_keeps_bold_markers_balanced(client):
    client.put("/api/notebook/necrons", json={"scheme": "**Szarekhan** – silver\n- more"})
    army = next(a for a in client.get("/api/overview").json()["armies"] if a["id"] == "necrons")
    assert army["scheme"] == "**Szarekhan** – silver"
