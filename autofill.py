"""Top up a roster that is legal except for being short on points.

Local models are good at picking a core but bad at arithmetic: they tend to stop
a few hundred points short. Instead of more LLM round trips, add points here,
preferring what tournament players actually take (the faction's "most-taken
units" from meta_guides.json) and never adding or growing the same datasheet
twice, so a gap is not filled with a pile of the cheapest unit.

Every step is checked with the full validator (rules engine and collection
stock), so the result is always as legal as the input.
"""
import copy
from typing import Callable

UNDER_STRENGTH = "Roster is under-strength"
STAPLES_PREFIX = "Most-taken units in recent winning lists (rank order): "
MAX_STEPS = 12

# Lower sorts first.
STAPLE, ENHANCEMENT, UPSIZE_OTHER, ADD_OTHER = range(4)

Validator = Callable[[dict], tuple[bool, list[str], list[str], dict]]


def only_short_on_points(errors: list[str]) -> bool:
    return bool(errors) and all(e.startswith(UNDER_STRENGTH) for e in errors)


def _has_enhancement(unit) -> bool:
    if not isinstance(unit, dict):
        return False
    value = str(unit.get("enhancement") or "").strip().lower()
    return value not in ("", "none", "null")


def drop_bad_enhancements(roster: dict, validate: Validator) -> tuple[dict, list[str]] | None:
    """Repair a roster whose only problems (besides points) come from enhancements.

    If the roster is legal apart from a points shortfall once all enhancements
    are removed, put them back one at a time and keep each one that does not
    break the list. Returns (repaired roster, warnings) or None if enhancements
    are not what makes the list illegal.
    """
    units = roster.get("units") if isinstance(roster, dict) else None
    if not isinstance(units, list):
        return None
    holders = [i for i, u in enumerate(units) if _has_enhancement(u)]
    if not holders:
        return None

    repaired = copy.deepcopy(roster)
    for i in holders:
        repaired["units"][i]["enhancement"] = None
    ok, errors, _, _ = validate(repaired)
    if not (ok or only_short_on_points(errors)):
        return None

    dropped = []
    for i in holders:
        trial = copy.deepcopy(repaired)
        trial["units"][i]["enhancement"] = units[i]["enhancement"]
        t_ok, t_errors, _, _ = validate(trial)
        if t_ok or only_short_on_points(t_errors):
            repaired = trial
            continue
        reason = next(e for e in t_errors if not e.startswith(UNDER_STRENGTH))
        dropped.append(f"Removed enhancement '{units[i]['enhancement']}': {reason}")
    return repaired, dropped


def meta_ranking(meta: dict) -> list[str]:
    """Names of the faction's most-taken units, in rank order (#1 first)."""
    for line in meta.get("core_combos", []):
        if line.startswith(STAPLES_PREFIX):
            return line[len(STAPLES_PREFIX):].split(", ")
    return []


def meta_staples(meta: dict, unit_lookup: dict) -> list[str]:
    """Unit ids of the faction's most-taken units that can be used, in rank order."""
    ids_by_name = {u["name"]: uid for uid, u in unit_lookup.items()}
    return [ids_by_name[n] for n in meta_ranking(meta) if n in ids_by_name]


def _sizes(unit: dict) -> list[int]:
    """Largest squad of each points tier: within a tier, extra models are free."""
    return sorted({o["models"] for o in unit["point_options"]})


def _min_cost(unit: dict, size: int) -> int:
    costs = [o["points"] for o in unit["point_options"] if o["models_min"] <= size <= o["models"]]
    return min(costs) if costs else 0


def _actions(roster: dict, result: dict, unit_lookup: dict, enhancements: list[dict],
             staple_rank: dict, avoid: set, touched: set):
    """Yield (category, rank, description, unit_id, new_roster) candidates."""
    entries = roster["units"]
    in_roster = {e["unit_id"] for e in entries}
    room = result["points_limit"] - result["total_points"]

    # Enhancements from the chosen detachments on characters without one.
    chosen = {d["name"] for d in result.get("detachments", [])}
    used = {str(e.get("enhancement") or "").lower() for e in entries}
    for i, entry in enumerate(entries):
        unit = unit_lookup[entry["unit_id"]]
        if entry.get("enhancement") or "character" not in unit["keywords"].lower():
            continue
        for enh in enhancements:
            if enh["detachment"] in chosen and enh["name"].lower() not in used:
                new = copy.deepcopy(roster)
                new["units"][i]["enhancement"] = enh["name"]
                new["units"][i]["_auto"] = "enhancement"
                yield (ENHANCEMENT, 0, f"Enhancement {enh['name']} on {unit['name']}", None, new)

    # Bigger squads for units already in the list.
    for i, entry in enumerate(entries):
        uid = entry["unit_id"]
        if uid in touched or uid in avoid:
            continue
        unit = unit_lookup[uid]
        for size in _sizes(unit):
            if size > entry["models"]:
                new = copy.deepcopy(roster)
                new["units"][i]["models"] = size
                new["units"][i]["_auto"] = "upsized"
                cat = STAPLE if uid in staple_rank else UPSIZE_OTHER
                yield (cat, staple_rank.get(uid, 99),
                       f"{unit['name']} enlarged {entry['models']} -> {size} models", uid, new)

    # New units: any staple (also as an extra copy), other units only if not taken yet.
    for uid, unit in unit_lookup.items():
        if uid in touched or uid in avoid:
            continue
        is_staple = uid in staple_rank
        if uid in in_roster and not is_staple:
            continue
        for size in _sizes(unit):
            if _min_cost(unit, size) > room:
                continue
            new = copy.deepcopy(roster)
            new["units"].append({"unit_id": uid, "models": size, "role": "Points fill", "_auto": "added"})
            yield (STAPLE if is_staple else ADD_OTHER, staple_rank.get(uid, 99),
                   f"Added {size}x {unit['name']}", uid, new)


def autofill(roster: dict, validate: Validator, unit_lookup: dict, enhancements: list[dict],
             staples: list[str], avoid: set) -> tuple[bool, list[str], list[str], dict, list[str]] | None:
    """Greedily add points until the roster is in its points window.

    Returns (ok, errors, warnings, result, notes) for the best roster reached,
    or None if no step could be taken.
    """
    ok, errors, warnings, result = validate(roster)
    if not only_short_on_points(errors):
        return None

    staple_rank = {uid: i for i, uid in enumerate(staples)}
    limit = result["points_limit"]
    touched: set = set()
    notes: list[str] = []

    for _ in range(MAX_STEPS):
        target_min = result["target_min"] or limit
        total = result["total_points"]
        if total >= target_min:
            break
        gap = target_min - total

        trials = []
        for cat, rank, desc, uid, new in _actions(roster, result, unit_lookup, enhancements,
                                                  staple_rank, avoid, touched):
            t_ok, t_errors, t_warnings, t_result = validate(new)
            if any(not e.startswith(UNDER_STRENGTH) for e in t_errors):
                continue  # illegal, over the limit, or not enough models in the collection
            cost = t_result["total_points"] - total
            if cost <= 0:
                continue
            trials.append(((cat, rank, abs(gap - cost)), cost, desc, uid, new,
                           (t_ok, t_errors, t_warnings, t_result)))
        if not trials:
            break

        # Stay in the most preferred category (meta staples first); within it,
        # finish in the points window if a single step can, else take the best step.
        best_cat = min(t[0][0] for t in trials)
        pool = [t for t in trials if t[0][0] == best_cat]
        finishing = [t for t in pool if t[5][0]]
        key, cost, desc, uid, roster, outcome = min(finishing or pool, key=lambda t: t[0])
        ok, errors, warnings, result = outcome
        notes.append(f"{desc} (+{cost} pts)")
        if uid:
            touched.add(uid)

    if not notes:
        return None
    return ok, errors, warnings, result, notes
