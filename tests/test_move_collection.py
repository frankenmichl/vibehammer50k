"""Moving a collection to another army with the same models."""


def add(client, faction, unit_id, name, battle_ready=0, built=0, owned=0, **extra):
    client.post("/api/inventory/update", json={"faction_id": faction, "unit_id": unit_id, "unit_name": name,
                                                "battle_ready": battle_ready, "built": built, "owned": owned, **extra})


def units(client, faction):
    return {u["unit_id"]: u for u in client.get(f"/api/units/{faction}").json()}


def test_astartes_collection_moves_to_a_successor_army(client):
    """The real case: a friend entered Adeptus Astartes, plays Raptors (Raven Guard successor)."""
    raptors = client.post("/api/custom-factions", json={"name": "Raptors", "base": "raven-guard"}).json()["id"]
    add(client, "adeptus-astartes", "captain", "Captain", battle_ready=1, notes="Green, Raptors colours", core=True)
    add(client, "adeptus-astartes", "intercessor-squad", "Intercessor Squad", battle_ready=10, owned=5)
    add(client, "adeptus-astartes", "sanguinary-guard", "Sanguinary Guard", built=3)   # Blood Angels only
    client.put("/api/notebook/adeptus-astartes", json={"scheme": "Dark green, black shoulder rims"})

    targets = [t["id"] for t in client.get("/api/inventory/move-targets/adeptus-astartes").json()]
    assert raptors in targets and "raven-guard" in targets and "necrons" not in targets

    r = client.post("/api/inventory/move", json={"source": "adeptus-astartes", "target": raptors})
    assert r.status_code == 200
    out = r.json()
    assert out["units"] == 2 and out["models"] == 16 and out["stayed"] == ["Sanguinary Guard"] and out["notebook"]

    moved = units(client, raptors)
    assert moved["captain"]["battle_ready"] == 1 and moved["captain"]["core"]
    assert moved["captain"]["notes"] == "Green, Raptors colours"
    assert moved["intercessor-squad"]["owned"] == 5
    assert client.get(f"/api/notebook/{raptors}").json()["scheme"] == "Dark green, black shoulder rims"
    left = units(client, "adeptus-astartes")
    assert left["captain"]["battle_ready"] == 0 and left["sanguinary-guard"]["built"] == 3


def test_moving_adds_to_what_the_target_has(client):
    add(client, "necrons", "necron-warriors", "Necron Warriors", battle_ready=10, notes="old")
    second = client.post("/api/custom-factions", json={"name": "Szarekhan", "base": "necrons"}).json()["id"]
    add(client, second, "necron-warriors", "Necron Warriors", battle_ready=5, notes="new")
    client.post("/api/inventory/move", json={"source": "necrons", "target": second, "notebook": False})
    w = units(client, second)["necron-warriors"]
    assert w["battle_ready"] == 15 and w["notes"] == "new / old"


def test_no_moves_between_different_model_pools(client):
    r = client.post("/api/inventory/move", json={"source": "necrons", "target": "orks"})
    assert r.status_code == 400
    assert client.post("/api/inventory/move", json={"source": "necrons", "target": "necrons"}).status_code == 400


def test_a_move_can_be_undone(client):
    add(client, "necrons", "overlord", "Overlord", battle_ready=1)
    second = client.post("/api/custom-factions", json={"name": "Szarekhan", "base": "necrons"}).json()["id"]
    client.post("/api/inventory/move", json={"source": "necrons", "target": second})
    snap = next(s for s in client.get("/api/backups").json()["snapshots"] if s["before_move"])
    client.post(f"/api/backups/{snap['name']}/restore")
    assert units(client, "necrons")["overlord"]["battle_ready"] == 1
