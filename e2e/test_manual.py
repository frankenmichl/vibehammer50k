"""Screenshots for docs/manual.md (make screenshots).

Builds a demo collection through the app's own API, clicks through the app in
the order of the manual and saves the pictures to docs/images/. Skipped in a
normal `make e2e` run.

Rules texts must never end up in the repository (AGENTS.md): datasheet
profiles and weapon tables are hidden before each picture; names and points
are fine, as in the test fixtures.
"""
import json
import os
from pathlib import Path

import pytest

from conftest import IPAD, PHONE, ROOT
from list_import import import_list

pytestmark = pytest.mark.skipif(not os.environ.get("MANUAL_SCREENSHOTS"), reason="only for make screenshots")
OUT = ROOT / "docs" / "images"
HIDE_RULES = """
  .stat-line, .table-wrap, table.weapons, .unit-details .weapons { display: none !important; }
"""
# (unit_id, battle ready, built, on the sprue, star)
NECRONS = [
    ("ctan-shard-of-the-nightbringer", 1, 0, 0, True), ("ctan-shard-of-the-void-dragon", 1, 0, 0, True),
    ("nekrosor-ammentar", 0, 1, 0, True), ("imotekh-the-stormlord", 1, 0, 0, False),
    ("orikan-the-diviner", 1, 0, 0, False), ("overlord", 1, 0, 1, False), ("lokhust-lord", 1, 0, 0, True),
    ("lokhust-destroyers", 3, 3, 0, True), ("skorpekh-lord", 0, 1, 0, False), ("skorpekh-destroyers", 3, 3, 0, False),
    ("ophydian-destroyers", 3, 0, 0, True), ("immortals", 10, 0, 0, False), ("necron-warriors", 10, 10, 20, False),
    ("flayed-ones", 0, 5, 5, False), ("tomb-blades", 0, 0, 3, False), ("canoptek-scarab-swarms", 3, 0, 0, False),
]
BLOOD_ANGELS = [("sanguinary-guard", 3, 0, 0, True), ("death-company-marines", 0, 5, 5, False),
                ("intercessor-squad", 10, 0, 0, False), ("sanguinary-priest", 0, 0, 1, False)]
NOTEBOOK = {
    "scheme": "**Szarekhan dynasty** – silver with teal energy\n\n- Base: Leadbelcher #888d8f\n"
              "- Shade: Nuln Oil, then Drakenhof Nightshade in the recesses\n"
              "- Glow: Tesseract Glow #2fd3b4 over white\n- Edge: Stormhost Silver",
    "basing": "Astrogranite, Martian Ironearth on the rims, a few green tufts.",
    "lore": "Awakened early under a dead moon; Phaeron Szarekh's will, held by Orikan's visions.",
    "notes": "- [x] Magnetize the Lokhust Destroyers\n- [ ] Paint the Ophydians before the next tournament",
    "ai_rules": "Always take the Nightbringer. No more than one unit of Warriors.",
}


@pytest.fixture(scope="module")
def demo(api, data_dir):
    """A collection worth looking at: Necrons (from the reference list) and a few Blood Angels."""
    for faction, units in (("necrons", NECRONS), ("blood-angels", BLOOD_ANGELS)):
        names = {u["unit_id"]: u["name"] for u in api.get(f"/api/units/{faction}").json()}
        for uid, ready, built, sprue, star in units:
            if uid not in names:
                continue
            r = api.post("/api/inventory/update", json={
                "faction_id": faction, "unit_id": uid, "unit_name": names[uid], "battle_ready": ready,
                "built": built, "owned": sprue, "core": star,
                "builds": [{"count": 3, "magnetized": True, "weapons": []}] if uid == "lokhust-destroyers" else []})
            assert r.status_code == 200, r.text
    api.put("/api/notebook/necrons", json=NOTEBOOK)
    api.post("/api/custom-factions", json={"name": "Szarekhan Dynasty", "base": "necrons"})
    # Another game: a game pack (made-up points, names only) and an army from it
    api.put("/api/settings", json={"other_games": True})
    # (name, section, min, max, points, per model, ready, built, sprue): made-up demo points
    units = [("Legion Praetor", "HQ", 1, 1, 100, 0, 1, 0, 0),
             ("Legion Tactical Squad", "Troops", 10, 20, 100, 10, 10, 10, 0),
             ("Legion Cataphractii Squad", "Elites", 5, 10, 200, 40, 0, 5, 0),
             ("Legion Rhino", "Transports", 1, 1, 50, 0, 1, 0, 1),
             ("Legion Spartan", "Heavy Support", 1, 1, 250, 0, 0, 0, 1)]
    pack = {"format": "vibehammer-game-pack", "version": 2,
            "game": {"name": "Horus Heresy", "edition": "3rd", "author": "Demo"},
            "organisations": [{"name": "Crusade (demo)", "slots": [
                {"section": "HQ", "min": 1, "max": 2}, {"section": "Troops", "min": 2, "max": 6},
                {"section": "Elites", "min": 0, "max": 3}, {"section": "Transports", "min": 0, "max": 6},
                {"section": "Heavy Support", "min": 0, "max": 3}]}],
            "factions": [{"name": "Legiones Astartes", "units": [
                {"name": n, "section": sec, "character": sec == "HQ",
                 "sizes": [{"min": lo, "max": hi, "points": pts, "per_model": per}],
                 "wargear": [{"name": "Special weapon", "points": 5, "max": 1, "per_models": 5}] if lo >= 5 else []}
                for n, sec, lo, hi, pts, per, *_ in units]}]}
    api.post("/api/games/import", content=json.dumps(pack))
    heresy = api.post("/api/custom-factions", json={"name": "Sons of Horus", "game": "horus-heresy",
                                                   "game_faction": "legiones-astartes"}).json()["id"]
    pack_units = {u["name"]: u["unit_id"] for u in api.get(f"/api/units/{heresy}").json()}
    for name, *_, ready, built, sprue in units:
        api.post("/api/inventory/update", json={"faction_id": heresy, "unit_id": pack_units[name], "unit_name": name,
                                                "battle_ready": ready, "built": built, "owned": sprue})
    heresy_list = api.post("/api/game-lists/check", json={"faction_id": heresy, "points_limit": 1000,
                                                          "organisation": "crusade-demo", "roster": {"units": [
        {"unit_id": pack_units["Legion Praetor"], "is_warlord": True},
        {"unit_id": pack_units["Legion Tactical Squad"], "models": 20, "wargear": {"special-weapon": 4}},
        {"unit_id": pack_units["Legion Tactical Squad"], "models": 10, "wargear": {"special-weapon": 2}},
        {"unit_id": pack_units["Legion Cataphractii Squad"], "models": 5},
        {"unit_id": pack_units["Legion Rhino"]}]}}).json()
    api.post("/api/lists", json={"faction_id": heresy, "name": "Spearhead", "result": heresy_list})
    # A list built from a real GW app export (names and points only), saved as if the AI had made it.
    parsed = import_list((ROOT / "tests" / "fixtures" / "gw_necrons_de_attached.txt").read_text())
    ids = {u["name"]: u["unit_id"] for u in parsed["units"]}
    roster = {"detachments": parsed["detachments"], "strategy":
              "Two C'tan Shards anchor the middle while the Lokhust and Skorpekh bricks strike the flanks; "
              "Ophydians and Flayed Ones come in late for objectives and Tomb Blades screen.",
              "units": [{"unit_id": u["unit_id"], "models": u["models"], "is_warlord": u["is_warlord"],
                         "attached_to": ids.get(u["leads"]) if u["leads"] else None,
                         "wargear": u["wargear_counts"] or None} for u in parsed["units"]]}
    result = api.post("/api/validate", json={"faction_id": "necrons", "roster": roster,
                                             "force_disposition": parsed["force_disposition"]}).json()
    saved = api.post("/api/lists", json={"faction_id": "necrons", "opponent_faction": "orks", "points_limit": 2000,
                                         "name": "Shards and Destroyers", "result": result}).json()
    lists_path = data_dir / "lists.json"
    data = json.loads(lists_path.read_text())
    for entry in data["lists"]:
        if entry["id"] == saved["id"]:
            entry["model"] = "qwen3.6:35b"
    lists_path.write_text(json.dumps(data))
    return saved["id"]


def snap(page, name: str, locator=None, size=IPAD):
    OUT.mkdir(parents=True, exist_ok=True)
    page.set_viewport_size(size)
    page.add_style_tag(content=HIDE_RULES)
    page.wait_for_timeout(300)
    (locator or page).screenshot(path=OUT / f"{name}.png")


def tab(page, name):
    page.click(f'[data-tab="{name}"]')
    page.wait_for_load_state("networkidle")


def test_manual_screenshots(page, demo):
    page.reload()
    page.wait_for_load_state("networkidle")
    snap(page, "overview")

    tab(page, "tab-inventory")
    page.select_option("#faction-select", "necrons")
    page.wait_for_selector("#units-list h3.inventory-section")
    page.click("#filter-owned-btn")                # only what the player owns
    page.wait_for_timeout(200)
    snap(page, "inventory")
    page.click("#notebook summary")
    page.wait_for_timeout(300)
    snap(page, "notebook", page.locator("#notebook"))
    page.click("#notebook summary")
    army = next(o for o in page.locator("#faction-select option").all() if "Sons of Horus" in o.inner_text())
    heresy_id = army.get_attribute("value")
    page.select_option("#faction-select", heresy_id)
    page.wait_for_selector("#units-list h3.inventory-section")
    snap(page, "other-game")
    page.select_option("#faction-select", "necrons")
    tab(page, "tab-lists")
    page.select_option("#lists-faction", heresy_id)
    page.locator(".saved-open").first.click()
    page.wait_for_selector("#game-list-edit")
    snap(page, "game-list")
    page.click("#game-list-edit")
    page.wait_for_selector("#game-status:has-text('legal')")
    snap(page, "game-list-editor")
    page.click("#game-list-cancel")

    tab(page, "tab-lists")
    page.select_option("#lists-faction", "necrons")
    page.wait_for_selector(f'[data-open="{demo}"]')
    snap(page, "saved-lists")
    page.click(f'[data-open="{demo}"]')
    page.wait_for_selector("#lists-output h3.roster-section")
    snap(page, "list")

    page.get_by_role("button", name="📱 For the GW app").click()
    page.wait_for_selector("#gw-body .gw-step")
    page.locator("#gw-body input[data-tick]").nth(0).check()
    page.locator("#gw-body input[data-tick]").nth(1).check()
    snap(page, "gw-checklist", page.locator("#gw-dialog"))
    page.click("#gw-close")

    page.get_by_role("button", name="✏️ Edit").click()
    page.wait_for_selector("#edit-status:has-text('legal')")
    page.wait_for_selector(".wg-edit .edit-row")
    snap(page, "editor")
    skorpekhs = page.locator(".edit-card").filter(has=page.locator(".edit-top strong", has_text="Skorpekh Destroyers"))
    skorpekhs.scroll_into_view_if_needed()
    snap(page, "editor-wargear", skorpekhs)
    page.click("#add-unit-btn")
    page.wait_for_selector("#picker-list h3.roster-section")
    snap(page, "unit-picker", page.locator("#unit-picker"))
    page.click("#picker-close")
    page.click("#edit-cancel")

    tab(page, "tab-builder")
    page.select_option("#builder-faction", "necrons")
    page.wait_for_load_state("networkidle")
    snap(page, "builder")
    page.fill("#opponent-list-text", (ROOT / "tests" / "fixtures" / "gw_orks.txt").read_text())
    page.click("#read-list-btn")
    page.wait_for_selector("#opponent-list-status:not(:empty)")
    page.locator("#opponent-list-text").evaluate("el => { el.scrollTop = 0; el.scrollIntoView({block: 'center'}); }")
    snap(page, "opponent-list")

    tab(page, "tab-games")
    page.click('[data-open-game="horus-heresy"]')
    page.wait_for_selector(".pack-unit")
    snap(page, "game-pack-editor", page.locator("#game-editor"))

    tab(page, "tab-data")
    page.evaluate("window.scrollTo(0, 0)")
    snap(page, "data")

    tab(page, "tab-lists")
    page.click(f'[data-open="{demo}"]')
    page.wait_for_selector("#lists-output h3.roster-section")
    snap(page, "phone-list", size=PHONE)
