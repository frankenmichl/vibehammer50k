"""make eval: real model runs summarized (here with the fake model)."""
import asyncio
import json

import eval as evaluation
from tests.rosters import VALID_NECRONS_POINTS, valid_necrons


def test_eval_writes_a_summary_per_army(fake_ollama, tmp_path):
    fake_ollama([valid_necrons()])
    out = asyncio.run(evaluation.main(["--armies", "necrons", "--out", str(tmp_path)]))
    [r] = json.loads((out / "results.json").read_text())
    assert r["army"] == "Necrons" and r["valid"] and r["points"] == VALID_NECRONS_POINTS
    assert r["attempts"] == 1 and r["model_best"] == VALID_NECRONS_POINTS and r["chapter_units"] is None
    table = (out / "results.md").read_text()
    assert "1 of 1 legal" in table and "| Necrons | Necrons | ✅ |" in table
    assert "=== necrons vs necrons" in (out / "runs.log").read_text()


def test_eval_counts_chapter_units(fake_ollama, tmp_path):
    fake_ollama([])        # no usable answer: an illegal empty list, still summarized
    out = asyncio.run(evaluation.main(["--armies", "blood-angels", "--out", str(tmp_path)]))
    [r] = json.loads((out / "results.json").read_text())
    assert not r["valid"] and r["chapter_units"] == 0
    assert evaluation.chapter_units("blood-angels", [{"unit_id": "sanguinary-guard"}, {"unit_id": "impulsor"}]) == 1
