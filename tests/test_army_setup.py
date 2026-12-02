"""Army setup chosen by the player: detachments and Force Disposition."""
from tests.rosters import valid_necrons
from tests.test_api import GENERATE


def test_detachments_endpoint(client):
    data = client.get("/api/detachments/necrons").json()
    assert {b["id"] for b in data["battle_sizes"]} == {"incursion", "strike-force"}
    cursed = next(d for d in data["detachments"] if d["name"] == "Cursed Legion")
    assert cursed == {"name": "Cursed Legion", "dp": 2, "dispositions": ["purge-the-foe"]}
    assert data["presets"][0] == {"rank": 1, "detachments": ["Cursed Legion", "Skyshroud Spearhead"], "dp": 3}


def test_chosen_detachments_are_the_only_ones_offered_and_are_enforced(client, fake_ollama):
    roster = valid_necrons()            # the model answers with Awakened Dynasty...
    roster["units"][0]["enhancement"] = None
    requests = fake_ollama([roster])
    data = client.post("/api/generate", json={
        **GENERATE, "detachments": ["Cursed Legion", "Skyshroud Spearhead"]}).json()
    system = requests[0]["messages"][0]["content"]
    assert "chosen by the player: use exactly these" in system
    assert "- Cursed Legion (2 DP)" in system and "- Awakened Dynasty" not in system
    # ...but the player's choice wins
    assert [d["name"] for d in data["detachments"]] == ["Cursed Legion", "Skyshroud Spearhead"]
    assert data["valid"] is True


def test_force_disposition_may_come_from_either_detachment(client, fake_ollama):
    """Rules: offered by at least one chosen detachment (Cursed Legion + Skyshroud share none)."""
    roster = valid_necrons()
    roster["units"][0]["enhancement"] = None
    for choice in ("purge-the-foe", "reconnaissance"):
        fake_ollama([roster])
        data = client.post("/api/generate", json={
            **GENERATE, "detachments": ["Cursed Legion", "Skyshroud Spearhead"], "force_disposition": choice}).json()
        assert data["force_disposition"] == choice
        assert not any("disposition" in w.lower() for w in data["warnings"])


def test_invalid_choices_are_rejected(client):
    r = client.post("/api/generate", json={**GENERATE, "detachments": ["Awakened Dynasty", "Cursed Legion"]})
    assert r.status_code == 400 and "5 DP" in r.json()["detail"]
    r = client.post("/api/generate", json={**GENERATE, "detachments": ["Waaagh! Tribe"]})
    assert r.status_code == 400 and "Unknown detachment" in r.json()["detail"]
    r = client.post("/api/generate", json={**GENERATE, "points_limit": 1000, "detachments": ["Awakened Dynasty"]})
    assert r.status_code == 400 and "allow 2 DP" in r.json()["detail"]


def test_meta_line_ups_that_dont_fit_incursion_are_left_out(client, fake_ollama):
    requests = fake_ollama(["{}"] * 4)
    client.post("/api/generate", json={**GENERATE, "points_limit": 1000})
    system = requests[0]["messages"][0]["content"]
    assert "Cursed Legion + Skyshroud Spearhead (3 DP)" not in system     # 3 DP > Incursion's 2
    requests = fake_ollama(["{}"] * 4)
    client.post("/api/generate", json={**GENERATE, "points_limit": 2000})
    assert "Cursed Legion + Skyshroud Spearhead (3 DP)" in requests[0]["messages"][0]["content"]


def test_an_incursion_list_over_budget_is_repaired_end_to_end(client, fake_ollama):
    from tests.test_repair import small_cursed_legion
    fake_ollama([small_cursed_legion()])
    data = client.post("/api/generate", json={**GENERATE, "points_limit": 1000}).json()
    assert data["valid"], data["errors"]
    assert len(data["detachments"]) == 1 and data["total_points"] <= 1000
    assert any("Dropped the detachment" in w for w in data["warnings"])
