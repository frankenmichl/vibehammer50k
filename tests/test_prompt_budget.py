"""The prompt must fit a local model's context with room for the answer and a
retry. A 2000-point Space Marine prompt measured 21,400 tokens of 24,576, and
the model built lists of 800-1600 points."""
from factions import label
from prompts import CANDIDATE_BUDGET_CHARS, _build_prompts, fit_candidates
from list_builder import ArmyContext

CHARS_PER_TOKEN = 2.66      # measured with the default local model
PROMPT_TOKEN_LIMIT = 15000  # 24,576 minus the answer (4,096) and a retry


def prompt_tokens(faction):
    ctx = ArmyContext(faction, 2000, "shopping", None, None)
    system, user = _build_prompts(label(faction), "Necrons", "", 2000, ctx.prompt_candidates, ctx.prompt_detachments,
                                  ctx.prompt_enhancements, ctx.meta, core_names=[], fixed_detachments=False,
                                  player_rules="")
    return (len(system) + len(user)) / CHARS_PER_TOKEN, ctx.prompt_candidates


def test_big_armies_fit():
    for faction in ("iron-hands", "space-wolves", "astra-militarum"):
        tokens, _ = prompt_tokens(faction)
        assert tokens < PROMPT_TOKEN_LIMIT, faction


def test_small_armies_keep_every_profile():
    _, lines = prompt_tokens("necrons")
    assert all("Weapons:" in line for line in lines if "Weapons" in line or "M" in line)
    assert sum("Weapons:" in line for line in lines) == len(lines)


def test_least_important_units_are_shortened_first():
    parts = [{"full": "x" * 100, "short": "x" * 10, "priority": p} for p in (0, 1, 2, 3)]
    lines = fit_candidates(parts, budget=320)
    assert [len(line) for line in lines] == [100, 100, 100, 10]
    assert sum(map(len, fit_candidates(parts, budget=0))) == 40
    assert CANDIDATE_BUDGET_CHARS >= 20000


def test_retry_feedback_suggests_concrete_units_for_a_points_gap():
    """A vague 'add 1210 pts' made the model write 50 Drop Pods in a row."""
    from prompts import retry_feedback
    ctx = ArmyContext("iron-hands", 2000, "shopping", None, None)
    roster = {"detachments": ["Gladius Task Force"], "units": [
        {"unit_id": "captain-in-terminator-armour", "models": 1, "is_warlord": True},
        {"unit_id": "terminator-assault-squad", "models": 5}]}
    _, errors, _, result = ctx.validate(roster)
    feedback = retry_feedback(errors, result, ctx.unit_lookup, ctx.staples)
    assert "These fit (points checked by the app)" in feedback
    assert "- terminator-assault-squad: 5 -> 10 models (+170 pts)" in feedback
    assert "Never repeat a cheap unit" in feedback


def test_chapters_without_own_meta_are_asked_for_chapter_units():
    """Real runs built the same generic list for Blood Angels, Space Wolves and
    Iron Hands, without a single chapter unit."""
    ctx = ArmyContext("blood-angels", 2000, "shopping", None, None)
    assert "The player plays Blood Angels" in ctx.chapter_note
    assert "at least two Blood Angels units" in ctx.chapter_note
    marked = [line for line in ctx.prompt_candidates if "CHAPTER UNIT" in line]
    assert any("Sanguinary Guard" in line for line in marked)
    assert not any("Wolf" in line for line in marked)           # only this chapter's units
    assert ArmyContext("necrons", 2000, "shopping", None, None).chapter_note == ""


def test_context_size_is_configurable(monkeypatch):
    import importlib

    import config
    monkeypatch.setenv("OLLAMA_NUM_CTX", "32768")
    assert importlib.reload(config).OLLAMA_NUM_CTX == 32768
    monkeypatch.setenv("OLLAMA_NUM_CTX", "2048")          # too small for any list: the floor
    assert importlib.reload(config).OLLAMA_NUM_CTX == 8192
    monkeypatch.delenv("OLLAMA_NUM_CTX")
    assert importlib.reload(config).OLLAMA_NUM_CTX == 24576


def test_ollama_gets_the_configured_context(client, fake_ollama, monkeypatch):
    import llm
    monkeypatch.setattr(llm, "OLLAMA_NUM_CTX", 32768)
    from tests.rosters import valid_necrons
    from tests.test_api import GENERATE
    requests = fake_ollama([valid_necrons()])
    assert client.post("/api/generate", json=GENERATE).status_code == 200
    assert requests[0]["options"]["num_ctx"] == 32768


def test_long_player_text_is_shortened_in_the_prompt():
    from prompts import MAX_OPPONENT_CHARS, _shorten
    assert _shorten("short", 10) == "short"
    long = _shorten("x" * 50_000, MAX_OPPONENT_CHARS)
    assert len(long) < MAX_OPPONENT_CHARS + 20 and long.endswith("(shortened)")
    system, user = _build_prompts("Necrons", "Orks", "y" * 50_000, 2000, [], [], [], {})
    assert len(user) < 10_000


def test_feedback_shows_where_the_model_miscounted():
    from prompts import miscounts
    result = {"total_points": 1650, "units": [{"unit_id": "immortals", "models": 10, "points": 130},
                                              {"unit_id": "necron-warriors", "models": 20, "points": 190}]}
    answer = {"total_points": 1950, "units": [{"unit_id": "immortals", "models": 10, "points": 130},
                                              {"unit_id": "necron-warriors", "models": 20, "points": 340}]}
    assert miscounts(answer, result) == ["- 20x necron-warriors: you counted 340, it costs 190",
                                         "- total: you counted 1950, the real total is 1650"]
    assert miscounts({"units": [{"unit_id": "immortals", "models": 10}]}, result) == []   # nothing claimed
    assert miscounts(None, result) == []
