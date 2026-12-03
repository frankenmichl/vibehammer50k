"""Clicking through the app in a headless browser (make e2e)."""
import re

from conftest import IPAD, PHONE, seed_list, shot
from tests.rosters import valid_necrons

SECTION_ORDER = ["Characters", "Battleline", "Dedicated Transports", "Fortifications", "Other Datasheets"]


def open_tab(page, tab: str):
    page.click(f'[data-tab="{tab}"]')
    page.wait_for_load_state("networkidle")


def open_saved_list(page, list_id: str):
    open_tab(page, "tab-lists")
    page.select_option("#lists-faction", "necrons")
    page.wait_for_load_state("networkidle")
    page.click(f'[data-open="{list_id}"]')
    page.wait_for_selector("#lists-output h3.roster-section")


def section_titles(page, selector: str) -> list[str]:
    """Heading texts as written (CSS shows them in capitals), without the count."""
    texts = page.locator(selector).evaluate_all("els => els.map(e => e.firstChild.textContent.trim())")
    return texts


def in_app_order(titles: list[str]) -> bool:
    return [SECTION_ORDER.index(t) for t in titles] == sorted(SECTION_ORDER.index(t) for t in titles)


def test_every_tab_loads(page):
    for tab in ("tab-overview", "tab-inventory", "tab-lists", "tab-builder", "tab-data"):
        open_tab(page, tab)
        assert page.locator(f"#{tab}").is_visible(), tab
    shot(page, "tabs-phone", PHONE)


def test_a_saved_list_shows_in_app_order(page, api):
    list_id = seed_list(api, valid_necrons(), "Order check")
    open_saved_list(page, list_id)
    titles = section_titles(page, "#lists-output h3.roster-section")
    assert titles[0] == "Characters" and in_app_order(titles), titles
    shot(page, "saved-list-ipad")


def test_gw_app_checklist(page, api):
    list_id = seed_list(api, valid_necrons(), "Checklist")
    open_saved_list(page, list_id)
    page.get_by_role("button", name="📱 For the GW app").click()
    page.wait_for_selector("#gw-body .gw-step")
    sections = page.locator("#gw-body h4").all_inner_texts()
    assert sections[:2] == ["Army", "ATTACHED UNITS"], sections
    # Tick a unit: it greys out and the progress line counts it
    page.locator("#gw-body input[data-tick]").nth(3).check()
    assert page.locator("#gw-progress").inner_text().startswith("1 of ")
    # German labels
    page.select_option("#gw-language", "de")
    page.wait_for_selector("#gw-body h4:has-text('ANGESCHLOSSENE EINHEITEN')")
    shot(page, "gw-checklist-ipad")
    page.click("#gw-close")


def edit_card(page, name: str):
    """The editor card of a unit by its title (other cards mention it in their 'Leads' menu)."""
    return page.locator(".edit-card").filter(has=page.locator(".edit-top strong", has_text=re.compile(f"^{name}$"))).first


def with_immortals():
    """The sample list with one Warriors squad swapped for Immortals (whole-unit weapon switch)."""
    roster = valid_necrons()
    roster["units"][3] = {"unit_id": "immortals", "models": 10}
    return roster


def test_editor_changes_wargear_and_saves(page, api):
    list_id = seed_list(api, with_immortals(), "To edit")
    open_saved_list(page, list_id)
    page.get_by_role("button", name="✏️ Edit").click()
    page.wait_for_selector("#edit-status:has-text('pts')")
    # Whole-unit switch: all ten Immortals take tesla carbines
    immortals = edit_card(page, "Immortals")
    immortals.locator(".wg-switch button", has_text="Tesla carbine").click()
    immortals.locator(".wg-switch button.active", has_text="Tesla carbine").wait_for()
    # Per-model stepper: one Warrior takes a gauss reaper
    warriors = edit_card(page, "Necron Warriors")
    reaper_row = warriors.locator(".wg-row", has_text="Gauss reaper")
    reaper_row.locator('[data-act="wg-more"]').click()
    warriors.locator(".wg-row.chosen", has_text="Gauss reaper").wait_for()
    page.wait_for_selector("#edit-status:has-text('legal')")
    shot(page, "editor-ipad")
    before = {x["id"] for x in api.get("/api/lists", params={"faction_id": "necrons"}).json()}
    page.click("#edit-save")                       # needs the X-Vibehammer header
    page.wait_for_selector("#lists-output h3.roster-section")
    after = {x["id"] for x in api.get("/api/lists", params={"faction_id": "necrons"}).json()}
    [new_id] = after - before
    edited = api.get(f"/api/lists/{new_id}").json()
    loadouts = [(u["unit_id"], u.get("loadout") or "") for u in edited["result"]["units"]]
    assert any(uid == "immortals" and "10x Tesla carbine" in text for uid, text in loadouts)
    assert any(uid == "necron-warriors" and "19x Gauss flayer, 1x Gauss reaper" in text for uid, text in loadouts)


def test_unit_picker_and_inventory_use_app_order(page, api):
    list_id = seed_list(api, valid_necrons(), "Picker")
    open_saved_list(page, list_id)
    page.get_by_role("button", name="✏️ Edit").click()
    page.wait_for_selector("#add-unit-btn")
    page.click("#add-unit-btn")
    page.wait_for_selector("#picker-list h3.roster-section")
    assert in_app_order(section_titles(page, "#picker-list h3.roster-section"))
    shot(page, "unit-picker-ipad")
    page.click("#picker-close")
    open_tab(page, "tab-inventory")
    page.select_option("#faction-select", "necrons")
    page.wait_for_selector("#units-list h3.inventory-section")
    titles = section_titles(page, "#units-list h3.inventory-section")
    assert titles[0] == "Characters" and in_app_order(titles), titles


def test_requests_without_the_app_header_are_refused(server):
    import httpx
    assert httpx.post(server + "/api/restore", content=b"{}").status_code == 403


def test_other_games_with_a_game_pack(page, api):
    """Settings -> Other games, a pack made in the 🎲 Games editor, an army from it,
    a unit added from the inventory, the pack exported."""
    assert page.locator("#games-tab-btn").is_hidden()          # off by default
    open_tab(page, "tab-data")
    page.check("#setting-other-games")
    page.wait_for_selector("#games-tab-btn:visible")

    # A new game with a faction and two units
    open_tab(page, "tab-games")
    page.once("dialog", lambda d: d.accept("Horus Heresy"))
    page.click("#new-game-btn")
    page.wait_for_selector("#game-editor:visible")
    page.fill('[data-pack="edition"]', "3rd")
    page.once("dialog", lambda d: d.accept("Legiones Astartes"))
    page.click("#pack-add-faction")
    for name, section, low, high, points, per in [("Legion Praetor", "HQ", 1, 1, 95, 0),
                                                  ("Legion Tactical Squad", "Troops", 10, 20, 100, 10)]:
        page.click("#pack-add-unit")
        row = page.locator(".pack-unit").last
        row.locator('[data-u="name"]').fill(name)
        row.locator('[data-u="section"]').fill(section)
        row.locator('[data-u="min"]').fill(str(low))
        row.locator('[data-u="max"]').fill(str(high))
        row.locator('[data-u="points"]').fill(str(points))
        row.locator('[data-u="per_model"]').fill(str(per))
    page.click("#pack-save")
    page.wait_for_selector("#pack-status:has-text('Saved')")
    shot(page, "game-pack-editor")
    pack = api.get("/api/games/horus-heresy").json()
    assert pack["game"]["edition"] == "3rd"
    assert [f["id"] for f in pack["factions"]] == ["legiones-astartes"]      # no temporary id
    assert pack["factions"][0]["units"][1]["sizes"] == [{"min": 10, "max": 20, "points": 100, "per_model": 10}]

    # An army of that game
    open_tab(page, "tab-inventory")
    page.click("#new-army-btn")
    page.click('[data-army-kind="game"]')
    page.fill("#new-army-name", "Sons of Horus")
    page.select_option("#new-army-game", "horus-heresy")
    page.select_option("#new-army-game-faction", "legiones-astartes")
    page.click("#new-army-create")
    page.wait_for_selector(".unit-title:has-text('Legion Tactical Squad')")
    assert section_titles(page, "#units-list h3.inventory-section") == ["HQ", "Troops"]
    assert "10-20 models: 100 pts +10 per model" in page.locator(".unit-card", has_text="Tactical").inner_text()

    # A unit added from the inventory lands in the pack
    page.click(".add-own-unit")
    page.fill("#own-unit-name", "Legion Cataphractii Squad")
    page.fill("#own-unit-section", "Elites")
    page.fill("#own-unit-min", "5")
    page.fill("#own-unit-max", "10")
    page.fill("#own-unit-points", "200")
    page.fill("#own-unit-per-model", "40")
    page.click("#own-unit-dialog button[type=submit]")
    page.wait_for_selector(".unit-title:has-text('Cataphractii')")
    units = api.get("/api/games/horus-heresy").json()["factions"][0]["units"]
    assert units[-1]["name"] == "Legion Cataphractii Squad" and units[-1]["sizes"][0]["per_model"] == 40

    # Export
    open_tab(page, "tab-games")
    with page.expect_download() as download:
        page.locator(".snapshot", has_text="Horus Heresy").get_by_text("⬇ Export").click()
    assert download.value.suggested_filename == "horus-heresy.vhpack.json"

    # Not offered where rules data is needed
    assert page.locator("#builder-faction option", has_text="Sons of Horus").count() == 0




def test_choices_are_remembered_across_reloads(page, api):
    """Remembered fields (army, settings) come back after a reload."""
    open_tab(page, "tab-inventory")
    options = page.locator("#faction-select option").evaluate_all("os => os.map(o => o.value)")
    choice = options[min(3, len(options) - 1)]
    page.select_option("#faction-select", choice)
    page.wait_for_load_state("networkidle")
    page.reload()
    page.wait_for_load_state("networkidle")
    assert page.locator("#faction-select").input_value() == choice
