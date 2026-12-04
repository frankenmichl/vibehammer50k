"""Build lists for several armies with a real model and summarize how it went.

    make eval                                  # the default armies, 2000 pts
    make eval ARGS="--armies blood-angels space-wolves --points 1000"
    python eval.py --provider anthropic --armies necrons

Runs one list after another (a local model handles one request at a time) and
writes to eval-results/<date-time>/ (git-ignored):
  results.md    a table per army: legal, points, attempts, seconds, how many
                points the model reached on its own, how many the app added,
                unreadable answers, chapter units (Space Marine chapters)
  results.json  everything, including each list's units and wargear
  runs.log      every step of every attempt
The table is rewritten after each army, so an interrupted run keeps what it has.

Real runs are slow and occupy the GPU: don't start one on someone else's
machine without asking (see AGENTS.md).
"""
import argparse
import asyncio
import json
import time
import traceback
from pathlib import Path

import list_builder
from config import BASE_DIR, DEFAULT_CLAUDE_MODEL, DEFAULT_OLLAMA_MODEL, DEFAULT_OLLAMA_URL, DEFAULT_OPENAI_URL
from database import fetch_units_for_faction
from factions import is_chapter_army, label, name_of, rules_faction, unit_faction

DEFAULT_RUNS = [  # (army, opponent): small and big armies, chapters with and without their own briefing
    ("necrons", "adeptus-astartes"), ("orks", "necrons"), ("aeldari", "necrons"), ("tyranids", "adeptus-astartes"),
    ("astra-militarum", "necrons"), ("iron-hands", "necrons"), ("blood-angels", "tyranids"),
    ("space-wolves", "orks"),
]


def chapter_units(army: str, units: list[dict]) -> int | None:
    """How many of the list's units only this chapter may field (None: not a chapter)."""
    if not is_chapter_army(army):
        return None
    chapter = name_of(rules_faction(army))
    restricted = {u["unit_id"]: u["restricted_to"] for u in fetch_units_for_faction(unit_faction(army))}
    return sum(restricted.get(u["unit_id"]) == chapter for u in units)


def _row(r: dict) -> str:
    chapter = "" if r["chapter_units"] is None else str(r["chapter_units"])
    s = r.get("summary") or {}
    meta = f"{s.get('meta', 0) + s.get('core', 0)}/{s['units']}" if s.get("units") else ""
    return (f"| {r['army']} | {r['opponent']} | {'✅' if r['valid'] else '❌'} | {r['points']} | {r['attempts']} | "
            f"{r['seconds']} | {r['model_best']} | {r['autofill_pts']} | {meta} | {r['unreadable']} | {chapter} | "
            f"{'; '.join(r['errors'])[:120]} |")


def write_summary(out: Path, results: list[dict], header: str) -> None:
    rows = "\n".join(_row(r) for r in results)
    legal = sum(r["valid"] for r in results)
    (out / "results.md").write_text(
        f"# {header}\n\n"
        f"{legal} of {len(results)} legal. Model best = most points the model reached on its own; "
        "Autofill = points the app added; Meta/core = units that are proven meta picks or the player's core, "
        "of all units; Chapter = chapter-only units in the list.\n\n"
        "| Army | Opponent | Legal | Points | Attempts | Seconds | Model best | Autofill | Meta/core | Unreadable | Chapter | Errors |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|---|\n" + rows + "\n")
    (out / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False))


async def run_one(army: str, opponent: str, args, say) -> dict:
    steps: list[dict] = []

    def progress(event: dict):
        if event.get("step") not in ("writing", "thinking", "text"):
            steps.append(event)
            say("   ", {k: v for k, v in event.items() if k != "errors"}, (event.get("errors") or [])[:3])

    started = time.time()
    res = await list_builder.generate_army_list(
        args.provider, args.url, args.model, army, opponent, "", args.points, args.mode, progress=progress)
    checked = [s.get("points", 0) for s in steps if s.get("step") == "checked"]
    fill = res.get("autofill") or []
    units = res.get("units") or []
    return {
        "army": label(army), "army_id": army, "opponent": label(opponent), "valid": bool(res.get("valid")),
        "points": res.get("total_points"), "attempts": res.get("attempts"), "seconds": int(time.time() - started),
        "model_best": max(checked) if checked else 0,
        "autofill_pts": sum(int(x.split("(+")[-1].split()[0]) for x in fill if "(+" in x),
        "unreadable": sum(s.get("step") == "invalid_json" for s in steps),
        # List quality, roughly: how many units are proven meta picks or the player's core
        "summary": res.get("summary") or {},
        # (model's own total, real total) per attempt: does it miscount or stop knowingly?
        "counts": [(s.get("claimed"), s.get("points")) for s in steps if s.get("step") == "checked"],
        "chapter_units": chapter_units(army, units),
        "errors": res.get("errors") or [], "warnings": res.get("warnings") or [], "autofill": fill,
        "units": [f"{u['models']}x {u['name']} ({u['points']})" + (" WARLORD" if u.get("is_warlord") else "")
                  + (f" -> {u.get('attached_to_name')}" if u.get("attached_to") else "") + f" | {u.get('loadout')}"
                  for u in units],
    }


async def main(argv=None) -> Path:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--armies", nargs="*", help="army ids (default: a mix of small and big armies)")
    p.add_argument("--opponent", default=None, help="opponent for all armies (default: one per army)")
    p.add_argument("--points", type=int, default=2000)
    p.add_argument("--mode", default="shopping", choices=["shopping", "owned", "built", "battle_ready"])
    p.add_argument("--provider", default="ollama", choices=["ollama", "anthropic", "openai"])
    p.add_argument("--url", default=None, help="server URL (default: OLLAMA_URL or OPENAI_BASE_URL)")
    p.add_argument("--model", default=None)
    p.add_argument("--out", default=None, help="output folder (default: eval-results/<date-time>)")
    args = p.parse_args(argv)
    args.url = args.url or (DEFAULT_OPENAI_URL if args.provider == "openai" else DEFAULT_OLLAMA_URL)
    args.model = args.model or (DEFAULT_CLAUDE_MODEL if args.provider == "anthropic" else DEFAULT_OLLAMA_MODEL)
    runs = [(a, args.opponent or "necrons") for a in args.armies] if args.armies else \
        [(a, args.opponent or o) for a, o in DEFAULT_RUNS]

    out = Path(args.out) if args.out else BASE_DIR / "eval-results" / time.strftime("%Y-%m-%d-%H%M")
    out.mkdir(parents=True, exist_ok=True)
    header = f"Eval {time.strftime('%Y-%m-%d %H:%M')}: {args.points} pts, {args.mode}, {args.provider} {args.model}"
    log = open(out / "runs.log", "a")

    def say(*parts):
        print(*parts, file=log, flush=True)

    print(f"{header}\nWriting to {out}", flush=True)
    results = []
    for army, opponent in runs:
        say(f"\n=== {army} vs {opponent} ({time.strftime('%H:%M:%S')})")
        try:
            r = await run_one(army, opponent, args, say)
        except Exception as exc:
            say("   FAILED:", repr(exc), traceback.format_exc())
            r = {"army": army, "army_id": army, "opponent": opponent, "valid": False, "points": 0, "attempts": 0,
                 "seconds": 0, "model_best": 0, "autofill_pts": 0, "unreadable": 0, "chapter_units": None,
                 "errors": [repr(exc)], "warnings": [], "autofill": [], "units": []}
        results.append(r)
        say(json.dumps(r, indent=1, ensure_ascii=False))
        write_summary(out, results, header)
        print(_row(r), flush=True)
    print(f"Done: {sum(r['valid'] for r in results)} of {len(results)} legal. See {out / 'results.md'}")
    return out


if __name__ == "__main__":
    asyncio.run(main())
