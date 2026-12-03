"""Other games (Horus Heresy, Kill Team...): game packs the player keeps and
shares as files, and armies whose units come from a pack. No rules texts."""
import json

HERESY = {
    "format": "vibehammer-game-pack", "version": 1,
    "game": {"name": "Horus Heresy", "edition": "3rd", "author": "A friend"},
    "sections": ["HQ", "Troops"],
    "factions": [{"name": "Legiones Astartes", "units": [
        {"name": "Legion Praetor", "section": "HQ", "character": True, "sizes": [{"min": 1, "max": 1, "points": 95}]},
        {"name": "Legion Tactical Squad", "section": "Troops",
         "sizes": [{"min": 10, "max": 20, "points": 100, "per_model": 10}]},
    ]}],
}


def import_pack(client, pack=HERESY, **params):
    return client.post("/api/games/import", params=params, content=json.dumps(pack))


def heresy_army(client, name="Sons of Horus"):
    import_pack(client)
    r = client.post("/api/custom-factions", json={"name": name, "game": "horus-heresy",
                                                  "game_faction": "legiones-astartes"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_settings_switch_other_games_on(client):
    assert client.get("/api/settings").json() == {"other_games": False}
    assert client.put("/api/settings", json={"other_games": True}).json()["other_games"] is True
    assert client.get("/api/settings").json()["other_games"] is True


def test_import_export_round_trip(client):
    pack = import_pack(client).json()
    assert pack["game"]["id"] == "horus-heresy" and pack["factions"][0]["id"] == "legiones-astartes"
    exported = client.get("/api/games/horus-heresy/export")
    assert exported.headers["content-disposition"].endswith('filename="horus-heresy.vhpack.json"')
    assert json.loads(exported.content) == pack
    summary = client.get("/api/games").json()
    assert summary == [{**pack["game"], "factions": [{"id": "legiones-astartes", "name": "Legiones Astartes",
                                                      "units": 2}]}]


def test_imported_packs_carry_no_rules_texts(client):
    """Unknown fields are dropped and names are single short lines, so no rules
    text travels along in a pack."""
    sneaky = json.loads(json.dumps(HERESY))
    unit = sneaky["factions"][0]["units"][0]
    unit["abilities"] = "Full rules text that must not travel"
    unit["description"] = "More text"
    sneaky["rules"] = {"core": "lots of text"}
    pack = import_pack(client, sneaky).json()
    text = json.dumps(pack)
    assert "rules text" not in text and "More text" not in text and "lots of text" not in text
    long_name = json.loads(json.dumps(HERESY))
    long_name["factions"][0]["units"][0]["name"] = "x" * 500
    assert import_pack(client, long_name, replace=True).status_code == 400


def test_import_refuses_other_files_and_asks_before_replacing(client):
    assert client.post("/api/games/import", content=b"not json").status_code == 400
    assert import_pack(client, {"format": "something-else"}).status_code == 400
    assert import_pack(client).status_code == 200
    assert import_pack(client).status_code == 409
    assert import_pack(client, replace=True).status_code == 200


def test_an_army_takes_its_units_from_the_pack(client):
    army = heresy_army(client)
    units = client.get(f"/api/units/{army}").json()
    assert [(u["name"], u["section"]) for u in units] == [("Legion Praetor", "HQ"), ("Legion Tactical Squad", "Troops")]
    assert units[1]["points"] == "10-20 models: 100 pts +10 per model"
    client.post("/api/inventory/update", json={"faction_id": army, "unit_id": "legion-tactical-squad",
                                               "unit_name": "Legion Tactical Squad", "battle_ready": 10,
                                               "built": 0, "owned": 10})
    assert client.get(f"/api/units/{army}").json()[1]["battle_ready"] == 10
    entry = next(f for f in client.get("/api/factions").json() if f["id"] == army)
    assert entry["game"] == "Horus Heresy"


def test_units_added_in_the_inventory_go_into_the_pack(client):
    army = heresy_army(client)
    r = client.post(f"/api/catalogue/{army}", json={"name": "Legion Cataphractii Squad", "section": "Elites",
                                                    "sizes": [{"min": 5, "max": 10, "points": 200, "per_model": 40}]})
    assert r.status_code == 200, r.text
    pack = client.get("/api/games/horus-heresy").json()
    assert "Elites" in pack["sections"]
    assert any(u["name"] == "Legion Cataphractii Squad" for u in pack["factions"][0]["units"])
    assert client.post(f"/api/catalogue/{army}", json={"name": "legion praetor"}).status_code == 400   # unique
    client.put(f"/api/catalogue/{army}/legion-praetor", json={"name": "Legion Centurion", "section": "HQ"})
    assert client.get(f"/api/units/{army}").json()[0]["name"] == "Legion Centurion"
    client.delete(f"/api/catalogue/{army}/legion-praetor")
    assert [u["name"] for u in client.get(f"/api/units/{army}").json()] == [
        "Legion Tactical Squad", "Legion Cataphractii Squad"]


def test_editing_a_pack_keeps_its_id_and_checks_it(client):
    pack = import_pack(client).json()
    pack["game"]["name"] = "The Horus Heresy"
    saved = client.put("/api/games/horus-heresy", json=pack).json()
    assert saved["game"]["id"] == "horus-heresy" and saved["game"]["name"] == "The Horus Heresy"
    pack["factions"][0]["units"].append({"name": "Legion Praetor"})        # duplicate name
    assert client.put("/api/games/horus-heresy", json=pack).status_code == 400


def test_a_game_in_use_cannot_be_deleted(client):
    heresy_army(client)
    assert client.delete("/api/games/horus-heresy").status_code == 400
    client.post("/api/games", json={"name": "Kill Team"})
    assert client.delete("/api/games/kill-team").status_code == 200


def test_game_packs_are_part_of_backups(client):
    heresy_army(client)
    backup = client.get("/api/backup").json()
    assert "horus-heresy" in backup["inventory"]["games"]


def test_only_armies_of_other_games_take_pack_units(client):
    assert client.post("/api/catalogue/necrons", json={"name": "Not a Necron"}).status_code == 400
    assert client.post("/api/custom-factions", json={"name": "No base, no game"}).status_code == 400
    assert client.post("/api/custom-factions", json={"name": "X", "game": "nope", "game_faction": "x"}).status_code == 400


HERESY_V2 = json.loads(json.dumps(HERESY))
HERESY_V2["version"] = 2
HERESY_V2["organisations"] = [{"name": "Crusade", "slots": [{"section": "HQ", "min": 1, "max": 2},
                                                           {"section": "Troops", "min": 1, "max": 4}]}]
tactical = HERESY_V2["factions"][0]["units"][1]
tactical["wargear"] = [{"name": "Volkite charger", "points": 5, "max": 1, "per_models": 5},
                       {"name": "Legion vexilla", "points": 10, "max": 1}]
tactical["max_per_list"] = 2


def game_list(client, army, units, **extra):
    return client.post("/api/game-lists/check", json={"faction_id": army, "roster": {"units": units},
                                                      "points_limit": 2000, **extra}).json()


def test_pack_v2_keeps_wargear_and_organisations(client):
    pack = import_pack(client, HERESY_V2).json()
    assert pack["organisations"][0]["slots"][0] == {"section": "HQ", "min": 1, "max": 2}
    unit = pack["factions"][0]["units"][1]
    assert unit["max_per_list"] == 2
    assert unit["wargear"][0] == {"id": "volkite-charger", "name": "Volkite charger", "points": 5,
                                  "max": 1, "per_models": 5}


def test_a_game_list_is_priced_and_checked(client):
    import_pack(client, HERESY_V2)
    army = client.post("/api/custom-factions", json={"name": "Sons of Horus", "game": "horus-heresy",
                                                     "game_faction": "legiones-astartes"}).json()["id"]
    ok = game_list(client, army, [
        {"unit_id": "legion-praetor", "is_warlord": True},
        {"unit_id": "legion-tactical-squad", "models": 15, "wargear": {"volkite-charger": 3, "legion-vexilla": 1}},
    ], organisation="crusade")
    assert ok["valid"], ok["errors"]
    squad = ok["units"][1]
    assert squad["points"] == 100 + 5 * 10 + 3 * 5 + 10          # 15 models, 3 volkite (1 per 5), a vexilla
    assert ok["total_points"] == 95 + squad["points"]
    assert [s["used"] for s in ok["slots"]] == [1, 1]
    assert "- 15x Legion Tactical Squad (3x Volkite charger, 1x Legion vexilla): 175 pts" in ok["text"]

    bad = game_list(client, army, [
        {"unit_id": "legion-tactical-squad", "models": 25, "is_warlord": True},
        {"unit_id": "legion-tactical-squad", "models": 10, "wargear": {"volkite-charger": 3}},
        {"unit_id": "legion-tactical-squad", "models": 10},
    ], organisation="crusade")
    assert not bad["valid"]
    text = " ".join(bad["errors"])
    for expected in ("25 models isn't a legal size", "at most 2 × Volkite charger with 10 models",
                     "at most 2 per list", "at least 1 HQ", "The Warlord must be a character"):
        assert expected in text, (expected, bad["errors"])
