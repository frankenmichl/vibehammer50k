"""Wargear options from the unit compositions."""
from wargear import options_line, wargear_options


def test_skorpekh_special_weapon_per_three_models():
    o = wargear_options("necrons", "skorpekh-destroyers")
    assert o["models"] == ["3–6 Skorpekh Destroyer"]
    assert o["choices"] == ["Skorpekh Destroyer: optional Plasmacyte"]
    assert o["limits"] == ["Plasmacyte: max 1, 2 at 6+ models"]


def test_mixed_units_and_caps():
    o = wargear_options("orks", "boyz")
    assert o["models"] == ["1–2 Nob", "9–18 Boy"]
    assert "Big Shoota: max 1 at 10+ models, 2 at 20+ models" in o["limits"]
    assert any(c.startswith("Boy: ") and "Rokkit Launcha" in c for c in o["choices"])


def test_simple_and_unknown_units():
    assert wargear_options("necrons", "necron-warriors")["choices"] == ["Necron Warrior: Gauss flayer / Gauss reaper"]
    assert wargear_options("necrons", "lokhust-destroyers")["limits"] == []
    assert wargear_options("necrons", "nonsense") == {"models": [], "choices": [], "limits": []}


def test_chapter_units_resolve_through_astartes():
    assert wargear_options("blood-angels", "intercessor-squad")["models"][0] == "1 Intercessor Sergeant"


def test_prompt_line_keeps_limits_and_drops_long_option_lists():
    line = options_line("adeptus-astartes", "intercessor-squad")
    assert "Limits: Grenade Launcher" in line
    assert "Thunder hammer" not in line                   # the Sergeant's 24 combinations stay out


def test_options_reach_the_prompt_datasheets_and_editor(client, fake_ollama):
    from tests.rosters import valid_necrons
    from tests.test_api import GENERATE
    requests = fake_ollama([valid_necrons()])
    client.post("/api/generate", json=GENERATE)
    user = requests[0]["messages"][1]["content"]
    assert "Limits: Plasmacyte: max 1, 2 at 6+ models" in user
    sheets = client.get("/api/datasheets/necrons", params={"units": "skorpekh-destroyers"}).json()
    assert sheets["skorpekh-destroyers"]["options"]["limits"] == ["Plasmacyte: max 1, 2 at 6+ models"]
    opts = client.get("/api/editor-options/necrons").json()
    assert opts["units"]["skorpekh-destroyers"]["wargear"]["choices"]
