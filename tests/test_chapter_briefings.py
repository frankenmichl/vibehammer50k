"""Chapter briefings (#4): a chapter without its own briefing shows and uses the
general Space Marine one, saving keeps statistics, and the chapter hint stays
until the chapter's own briefing is about the chapter."""
import json

from list_builder import ArmyContext


def test_a_chapter_shows_whose_briefing_it_gets(client):
    meta = client.get("/api/meta/blood-angels").json()
    assert meta["inherited"] is True and meta["source_faction"] == "adeptus-astartes"
    assert meta["source_name"]


def test_saving_text_keeps_the_statistics(client):
    pack = {"format": "vibehammer-meta-pack", "version": 1, "about": {"updated": "2026-12-01"},
            "factions": {"necrons": {"preferred_detachments": [], "core_combos": [], "avoid_units": [],
                                     "units": [{"name": "Overlord", "share": 0.5}]}}}
    client.post("/api/meta-pack", content=json.dumps(pack))
    client.post("/api/meta/necrons", json={"preferred_detachments": ["Awakened Dynasty (3 DP)"],
                                          "core_combos": [], "avoid_units": []})
    meta = client.get("/api/meta/necrons").json()
    assert meta["preferred_detachments"] == ["Awakened Dynasty (3 DP)"]
    assert meta["units"] == [{"name": "Overlord", "share": 0.5}]       # not lost by editing the text


def test_a_copy_of_the_general_briefing_keeps_the_chapter_hint(client):
    general = client.get("/api/meta/blood-angels").json()
    client.post("/api/meta/blood-angels", json={k: general[k] for k in
                                               ("preferred_detachments", "core_combos", "avoid_units")})
    ctx = ArmyContext("blood-angels", 2000, "shopping", None, None)
    assert "The player plays Blood Angels" in ctx.chapter_note and ctx.chapter_ids


def test_a_briefing_about_the_chapter_replaces_the_hint(client):
    client.post("/api/meta/blood-angels", json={"preferred_detachments": [], "avoid_units": [],
                                                "core_combos": ["Sanguinary Guard with a Sanguinary Priest"]})
    ctx = ArmyContext("blood-angels", 2000, "shopping", None, None)
    assert ctx.chapter_note == "" and not ctx.chapter_ids
