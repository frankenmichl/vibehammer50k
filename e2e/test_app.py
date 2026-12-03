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
