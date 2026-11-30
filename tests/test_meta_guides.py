"""meta_guides.json must only name detachments and units the list builder can use."""
import json
import re

import pytest

import config
from database import fetch_all_faction_ids, fetch_detachments_for_faction, fetch_units_for_faction

GUIDES = json.loads(config.META_PATH.read_text(encoding="utf-8"))
FACTIONS = sorted(f for f in GUIDES if not f.startswith("_"))
STAPLES_PREFIX = "Most-taken units in recent winning lists (rank order): "


def test_meta_factions_exist():
    assert set(FACTIONS) <= set(fetch_all_faction_ids())


@pytest.mark.parametrize("faction", FACTIONS)
def test_entries_have_expected_shape(faction):
    entry = GUIDES[faction]
    assert set(entry) == {"preferred_detachments", "core_combos", "avoid_units"}
    assert all(isinstance(v, list) and all(isinstance(s, str) for s in v) for v in entry.values())


@pytest.mark.parametrize("faction", FACTIONS)
def test_preferred_detachments_are_legal(faction):
    dets = {d["name"]: d["detachment_points"] for d in fetch_detachments_for_faction(faction)}
    for line in GUIDES[faction]["preferred_detachments"]:
        m = re.fullmatch(r"(.+) \((\d+) DP\)", line)
        assert m, f"unexpected format: {line!r}"
        names = m.group(1).split(" + ")
        assert all(n in dets for n in names), f"{faction}: unknown detachment in {line!r}"
        assert sum(dets[n] for n in names) == int(m.group(2)) <= 3


@pytest.mark.parametrize("faction", FACTIONS)
def test_staple_units_exist(faction):
    names = {u["name"] for u in fetch_units_for_faction(faction)}
    staples = [c for c in GUIDES[faction]["core_combos"] if c.startswith(STAPLES_PREFIX)]
    for line in staples:
        for unit in line[len(STAPLES_PREFIX):].split(", "):
            assert unit in names, f"{faction}: unknown unit {unit!r}"


@pytest.mark.parametrize("faction", FACTIONS)
def test_staple_units_are_legal_for_the_faction(faction):
    units = fetch_units_for_faction(faction)
    generic = {u["name"] for u in units if not u["restricted_to"]}
    # e.g. "Impulsor" exists both generic and Black Templars-only; only flag chapter-only names
    restricted = {u["name"] for u in units if u["restricted_to"]} - generic
    text = " ".join(GUIDES[faction]["core_combos"])
    assert not [n for n in restricted if n in text]
