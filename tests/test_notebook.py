"""Hobby notebook per army."""


def test_notebook_round_trip_and_separate_per_army(client):
    empty = client.get("/api/notebook/necrons").json()
    assert empty == {"scheme": "", "basing": "", "lore": "", "notes": "", "ai_rules": "", "updated": None}
    saved = client.put("/api/notebook/necrons", json={"scheme": "Leadbelcher, Nuln Oil", "basing": "Astrogranite"}).json()
    assert saved["scheme"] == "Leadbelcher, Nuln Oil" and saved["lore"] == "" and saved["updated"]
    assert client.get("/api/notebook/necrons").json()["basing"] == "Astrogranite"
    assert client.get("/api/notebook/blood-angels").json()["scheme"] == ""


def test_notebook_survives_inventory_changes(client):
    client.put("/api/notebook/necrons", json={"scheme": "Gold and green"})
    client.post("/api/inventory/update", json={"faction_id": "necrons", "unit_id": "overlord",
                                                "unit_name": "Overlord", "battle_ready": 1, "built": 0, "owned": 0})
    assert client.get("/api/notebook/necrons").json()["scheme"] == "Gold and green"
    units = {u["unit_id"]: u for u in client.get("/api/units/necrons").json()}
    assert units["overlord"]["battle_ready"] == 1


def test_clearing_every_section_removes_the_notebook(client):
    client.put("/api/notebook/necrons", json={"notes": "x"})
    assert client.put("/api/notebook/necrons", json={"notes": "  "}).json()["updated"] is None


def test_deleting_an_own_army_deletes_its_notebook(client):
    ft = client.post("/api/custom-factions", json={"name": "Flesh Tearers", "base": "blood-angels"}).json()["id"]
    client.put(f"/api/notebook/{ft}", json={"scheme": "Darker red, black helmets"})
    client.delete(f"/api/custom-factions/{ft}")
    ft = client.post("/api/custom-factions", json={"name": "Flesh Tearers", "base": "blood-angels"}).json()["id"]
    assert client.get(f"/api/notebook/{ft}").json()["scheme"] == ""
