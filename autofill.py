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
CHAPTER, STAPLE, ENHANCEMENT, UPSIZE_OTHER, ADD_OTHER = range(5)
# A Space Marine chapter list should have some of its own units; below this,
# autofill adds chapter units first (the general briefing never names them).
MIN_CHAPTER_UNITS = 2
# A second copy of a staple ranks after every staple not in the list yet
# (real runs kept adding a second 10-man Terminator Assault Squad).
COPY_PENALTY = 100

Validator = Callable[[dict], tuple[bool, list[str], list[str], dict]]


def only_short_on_points(errors: list[str]) -> bool:
    return bool(errors) and all(e.startswith(UNDER_STRENGTH) for e in errors)


def meta_ranking(meta: dict) -> list[str]:
    """Names of the faction's most-taken units, in rank order (#1 first): from
    the structured statistics if the briefing has them, else its text line."""
    if meta.get("units"):
        ranked = sorted(meta["units"], key=lambda u: -(u.get("share") or 0))
        return [u["name"] for u in ranked if u.get("name")]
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
             staple_rank: dict, avoid: set, touched: set, chapter_ids: frozenset = frozenset(),
             leader_map: dict | None = None):
    """Yield (category, rank, description, unit_id, new_roster) candidates."""
    entries = roster["units"]
    in_roster = {e["unit_id"] for e in entries}
    led = {e.get("attached_to") for e in entries if e.get("attached_to")}
    want_chapter = bool(chapter_ids) and sum(e["unit_id"] in chapter_ids for e in entries) < MIN_CHAPTER_UNITS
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
            entry = {"unit_id": uid, "models": size, "role": "Points fill", "_auto": "added"}
            # A character joins a unit in the list it can lead (one nobody leads
            # yet), instead of standing around on its own.
            is_character = "character" in unit["keywords"].lower()
            target = next((t for t in (leader_map or {}).get(uid, []) if t in in_roster and t not in led), None)
            if target:
                entry["attached_to"] = target
            new = copy.deepcopy(roster)
            new["units"].append(entry)
            leads = f" leading {unit_lookup[target]['name']}" if target else ""
            if want_chapter and uid in chapter_ids and uid not in in_roster:
                # squads first, then characters that can lead someone, then the rest
                cat, rank = CHAPTER, 0 if not is_character else 1 if target else 2
            else:
                cat = STAPLE if is_staple else ADD_OTHER
                rank = staple_rank.get(uid, 99) + (COPY_PENALTY if uid in in_roster else 0)
            yield (cat, rank, f"Added {size}x {unit['name']}{leads}", uid, new)


def autofill(roster: dict, validate: Validator, unit_lookup: dict, enhancements: list[dict],
             staples: list[str], avoid: set, chapter_ids: frozenset = frozenset(),
             leader_map: dict | None = None,
             ) -> tuple[bool, list[str], list[str], dict, list[str]] | None:
    """Greedily add points until the roster is in its points window.

    Returns (ok, errors, warnings, result, notes) for the best roster reached,
    or None if no step could be taken.
    """
    # The rules check accepts ids loosely ("cadian-command-squad-2"); use the
    # ids it resolved, so every unit here is a known one.
    from roster_check import resolve_unit_id
    roster = copy.deepcopy(roster)
    units = []
    for entry in roster.get("units") or []:
        if not isinstance(entry, dict):
            continue
        uid = entry.get("unit_id") if entry.get("unit_id") in unit_lookup else \
            resolve_unit_id(str(entry.get("unit_id") or ""), unit_lookup)
        if uid is not None:
            units.append({**entry, "unit_id": uid})
    roster["units"] = units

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
                                                  staple_rank, avoid, touched, chapter_ids, leader_map):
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
        # A copy of a unit already in the list only when nothing else in the
        # category helps: enlarging a squad over two steps beats a second
        # 10-man Terminator squad that would finish in one.
        not_copies = [t for t in pool if t[0][1] < COPY_PENALTY]
        pool = not_copies or pool
        finishing = [t for t in pool if t[5][0]]
        key, cost, desc, uid, roster, outcome = min(finishing or pool, key=lambda t: t[0])
        ok, errors, warnings, result = outcome
        notes.append(f"{desc} (+{cost} pts)")
        if uid:
            touched.add(uid)

    if not notes:
        return None
    return ok, errors, warnings, result, notes
