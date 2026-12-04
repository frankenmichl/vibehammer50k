"""Meta briefing v2 (shares, detachments with their staples, standing) and meta
packs: the briefing as a file, statistics only."""
import json

import meta
from autofill import meta_ranking
from prompts import _build_prompts

NECRONS_V2 = {
    "preferred_detachments": ["Awakened Dynasty (3 DP)"],
    "core_combos": ["Lokhust Lord can lead Lokhust Destroyers"],
    "avoid_units": [],
    "units": [{"name": "Lokhust Destroyers", "share": 0.4}, {"name": "Nekrosor Ammentar", "share": 0.62}],
    "detachments": [{"name": "Awakened Dynasty", "dp": 3, "share": 0.35, "win_rate": 0.54,
                     "staples": ["Lokhust Destroyers", "Lokhust Lord"]}],
    "standing": {"rank": 21, "of": 28, "win_rate": 0.468, "games": 917},
    "updated": "2026-12-01",
}


def necron_detachments():
    from database import fetch_detachments_for_faction
    return fetch_detachments_for_faction("necrons")


def pack(factions, **about):
    return {"format": "vibehammer-meta-pack", "version": 1,
            "about": {"source": "test", "window": "four weeks to 1 Dec 2026", "updated": "2026-12-01", **about},
            "factions": factions}


def test_import_export_round_trip(client):
    r = client.post("/api/meta-pack", content=json.dumps(pack({"necrons": NECRONS_V2})))
    assert r.status_code == 200 and r.json()["factions"] == 1
    exported = json.loads(client.get("/api/meta-pack").content)
    assert exported["factions"]["necrons"]["units"][1] == {"name": "Nekrosor Ammentar", "share": 0.62}
    assert exported["about"]["updated"] == "2026-12-01"
    assert "orks" in exported["factions"]            # other factions keep the shipped briefing


def test_packs_carry_statistics_not_texts(client):
    sneaky = json.loads(json.dumps(NECRONS_V2))
    sneaky["rules"] = "Full rules text"
    sneaky["units"][0]["description"] = "More text"
    clean = meta.clean_meta_pack(pack({"necrons": sneaky}))["factions"]["necrons"]
    assert "rules" not in clean and "description" not in clean["units"][0]
    long_line = json.loads(json.dumps(NECRONS_V2))
    long_line["core_combos"] = ["x" * 2000]
    assert client.post("/api/meta-pack", content=json.dumps(pack({"necrons": long_line}))).status_code == 400
    bad_share = json.loads(json.dumps(NECRONS_V2))
    bad_share["units"][0]["share"] = 62                # percent instead of a fraction
    assert client.post("/api/meta-pack", content=json.dumps(pack({"necrons": bad_share}))).status_code == 400
    assert client.post("/api/meta-pack", content=b'{"format": "other"}').status_code == 400


def test_prompt_and_autofill_use_the_statistics():
    assert meta_ranking(NECRONS_V2) == ["Nekrosor Ammentar", "Lokhust Destroyers"]      # by share
    system, _ = _build_prompts("Necrons", "Orks", "", 2000, [], necron_detachments(), [], NECRONS_V2)
    assert "Awakened Dynasty (3 DP, in 35% of lists, 54% wins): usually with Lokhust Destroyers, Lokhust Lord" in system
    assert "Nekrosor Ammentar 62%" in system
    assert "Proven Detachments" not in system          # the statistics line replaces it


def test_version_1_briefings_still_work():
    old = {"preferred_detachments": ["Awakened Dynasty (3 DP)"],
           "core_combos": ["Most-taken units in recent winning lists (rank order): Overlord, Immortals"]}
    assert meta_ranking(old) == ["Overlord", "Immortals"]
    system, _ = _build_prompts("Necrons", "Orks", "", 2000, [], necron_detachments(), [], old)
    assert "Proven Detachments: Awakened Dynasty (3 DP)" in system


def test_stale_briefing_is_flagged(client):
    info = client.get("/api/data-info").json()
    dataslate = info["rules"]["dataslate"]
    client.post("/api/meta-pack", content=json.dumps(pack({"necrons": NECRONS_V2}, updated="2000-01-01")))
    assert client.get("/api/data-info").json()["meta"]["stale"] is bool(dataslate)
    client.post("/api/meta-pack", content=json.dumps(pack({"necrons": NECRONS_V2}, updated="2999-01-01")))
    assert client.get("/api/data-info").json()["meta"]["stale"] is False
