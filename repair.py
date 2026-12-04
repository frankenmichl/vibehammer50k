"""Fix a nearly-legal roster with small edits instead of another model round.

The local model often repeats the same mistake on every retry: a Leader on a
unit it may not lead, a Support character left on its own, a list 15 points
over the limit, an enhancement on the wrong bearer. Each of these has an
obvious fix, so try small edits one at a time:

- drop a detachment when they cost more DP than the battle size allows;
- move a Leader to a unit it may lead that has no Leader yet, or detach it;
- remove an enhancement;
- shrink a squad to a smaller legal size (only while over the points limit).

Every candidate is checked with the full validator, and an edit is kept only if
it leaves fewer problems. Being short on points is not counted as a problem
here: the autofill step tops the list up afterwards.
"""
import copy
import re
from typing import Callable

from autofill import UNDER_STRENGTH

Validator = Callable[[dict], tuple[bool, list[str], list[str], dict]]

OVER_LIMIT = "Points limit exceeded"
MAX_EDITS = 6


def _problems(errors: list[str]) -> list[str]:
    return [e for e in errors if not e.startswith(UNDER_STRENGTH)]


def _score(validated) -> tuple:
    """Lower is better: fewer problems, then less over the limit, then more points kept."""
    _, errors, _, result = validated
    over = max(0, result["total_points"] - result["points_limit"])
    return (len(_problems(errors)), over, -result["total_points"])


def _cheaper_sizes(unit: dict, count: int) -> list[int]:
    """For each cheaper price tier, its largest squad size (biggest first).
    Within a tier every size costs the same, so 20 -> 19 Poxwalkers saves nothing."""
    tiers = [o for o in unit.get("point_options") or [] if o.get("unit_count_min", 1) <= 1]
    current = next((o["points"] for o in tiers if o["models_min"] <= count <= o["models"]), None)
    if current is None:
        return []
    best: dict[int, int] = {}
    for o in tiers:
        if o["points"] < current and o["models"] < count:
            best[o["points"]] = max(best.get(o["points"], 0), o["models"])
    return [best[p] for p in sorted(best, reverse=True)]


def _candidates(roster: dict, result: dict, errors: list[str], unit_lookup: dict, leader_map: dict,
                keep: frozenset = frozenset()):
    """Yield (description, edited roster) for every single small edit worth trying."""
    units = roster["units"]
    present = [u.get("unit_id") for u in units if isinstance(u, dict)]
    led = {u.get("attached_to") for u in units if isinstance(u, dict) and u.get("attached_to")}
    problem_text = " ".join(_problems(errors))
    over = result["total_points"] > result["points_limit"]

    # Detachments over the battle size's DP budget: try dropping one of them.
    detachments = roster.get("detachments")
    if "Detachments cost" in problem_text and isinstance(detachments, list) and len(detachments) > 1:
        for j, det in enumerate(detachments):
            edited = copy.deepcopy(roster)
            edited["detachments"] = detachments[:j] + detachments[j + 1:]
            yield f"Dropped the detachment {det} (over the DP budget)", edited

    # More copies of a datasheet than allowed ("army includes 8 eradicator-squad-...
    # units, over the limit of 3"): keep the first ones, drop the rest in one edit
    # (dropping one at a time wouldn't make the problem go away, so greedy would stop).
    for unit_id, limit in re.findall(r"includes \d+ ([a-z0-9-]+) units, over the limit of (\d+)", problem_text):
        idx = [i for i, u in enumerate(units) if isinstance(u, dict) and u.get("unit_id") == unit_id]
        extra = set(idx[int(limit):])
        if extra:
            edited = copy.deepcopy(roster)
            edited["units"] = [u for i, u in enumerate(units) if i not in extra]
            led_ids = {x.get("unit_id") for x in edited["units"] if isinstance(x, dict)}
            for x in edited["units"]:   # nobody leads a unit that is gone
                if isinstance(x, dict) and x.get("attached_to") and x["attached_to"] not in led_ids:
                    x["attached_to"] = None
            name = unit_lookup.get(unit_id, {}).get("name", unit_id)
            yield f"Left out {len(extra)} extra {name} (at most {limit})", edited

    # Units the model made up ("Unknown unit_id 'deathwatch-veterans'"): leave them
    # out, all at once; autofill tops up the points afterwards.
    unknown = set(re.findall(r"Unknown unit_id '([^']+)'", problem_text))
    if unknown:
        edited = copy.deepcopy(roster)
        edited["units"] = [u for u in units if not (isinstance(u, dict) and str(u.get("unit_id")) in unknown)]
        yield f"Left out {', '.join(sorted(unknown))} (not a unit of this army)", edited

    # Units that can't lead anyone but claim an attachment (the model writing
    # "attached_to" for a Drop Pod's passengers): all of them at once, since the
    # rules check reports two Drop Pods as one problem and detaching one alone
    # wouldn't make it go away.
    not_leaders = [i for i, u in enumerate(units) if isinstance(u, dict) and u.get("attached_to")
                   and u.get("unit_id") not in leader_map]
    if len(not_leaders) > 1 and "attach" in problem_text:     # one alone: the per-unit edit below
        edited = copy.deepcopy(roster)
        for i in not_leaders:
            edited["units"][i]["attached_to"] = None
        names = sorted({unit_lookup.get(units[i]["unit_id"], {}).get("name", units[i]["unit_id"]) for i in not_leaders})
        yield f"{', '.join(names)} no longer attached to other units (only leaders can be)", edited

    for i, u in enumerate(units):
        if not isinstance(u, dict) or u.get("unit_id") not in unit_lookup:
            continue
        name = unit_lookup[u["unit_id"]]["name"]
        mentioned = f"'{name}'" in problem_text or u["unit_id"] in problem_text

        # Leaders: move to a free unit they may lead, or detach. A non-leader that
        # claims to be attached somewhere (the model mixing up directions) is detached.
        current = u.get("attached_to")
        if mentioned and u["unit_id"] in leader_map:
            # Free units first; then ones that already have a leader, since a Support
            # character may join a unit alongside its Leader (the rules check decides).
            targets = [t for t in leader_map[u["unit_id"]] if t in present and t != current]
            for target in sorted(targets, key=lambda t: t in led):
                edited = copy.deepcopy(roster)
                edited["units"][i]["attached_to"] = target
                yield f"{name} now leads {unit_lookup[target]['name']}", edited
        # A character that must join a unit but has none it can join: leave it out
        # (the points are topped up afterwards).
        if mentioned and "must attach" in problem_text and f"{u['unit_id']} is a" in problem_text:
            edited = copy.deepcopy(roster)
            del edited["units"][i]
            yield f"Left out {name} (no unit in the list it can join)", edited
        if mentioned and current:
            edited = copy.deepcopy(roster)
            edited["units"][i]["attached_to"] = None
            target_name = unit_lookup.get(current, {}).get("name", current)
            yield (f"{name} no longer leads {target_name}" if u["unit_id"] in leader_map
                   else f"{name} is no longer attached to {target_name}"), edited

        # Warlord on a unit that can't be one: hand the role to an eligible character.
        if mentioned and u.get("is_warlord") and "warlord" in problem_text.lower():
            for j, other in enumerate(units):
                o_unit = unit_lookup.get(other.get("unit_id")) if isinstance(other, dict) else None
                if j != i and o_unit and o_unit.get("warlord_eligible"):
                    edited = copy.deepcopy(roster)
                    edited["units"][i]["is_warlord"] = False
                    edited["units"][j]["is_warlord"] = True
                    yield f"{o_unit['name']} is now the Warlord instead of {name}", edited

        # Enhancements: remove one that is named in a problem, or any while over the limit.
        enh = str(u.get("enhancement") or "").strip()
        if enh and enh.lower() not in ("none", "null") and (over or mentioned or enh.lower() in problem_text.lower()):
            edited = copy.deepcopy(roster)
            edited["units"][i]["enhancement"] = None
            yield f"Removed enhancement '{enh}' from {name}", edited

        # Well over the limit (more than shrinking a squad can save): leave out a
        # whole unit, never a core unit or the Warlord. Autofill tops up again.
        if result["total_points"] - result["points_limit"] > 100 and u["unit_id"] not in keep \
                and not u.get("is_warlord"):
            edited = copy.deepcopy(roster)
            del edited["units"][i]
            for x in edited["units"]:      # nobody leads a unit that is gone
                if isinstance(x, dict) and x.get("attached_to") == u["unit_id"] and \
                        not any(y.get("unit_id") == u["unit_id"] for y in edited["units"] if isinstance(y, dict)):
                    x["attached_to"] = None
            yield f"Left out {name} (the list was over the points limit)", edited

        # Over the limit: shrink a squad to the next smaller legal size.
        if over:
            try:
                count = int(u.get("models"))
            except (TypeError, ValueError):
                continue
            for size in _cheaper_sizes(unit_lookup[u["unit_id"]], count):
                edited = copy.deepcopy(roster)
                edited["units"][i]["models"] = size
                yield f"Reduced {name} from {count} to {size} models", edited


def fix_roster(roster: dict, validate: Validator, unit_lookup: dict, leader_map: dict,
               max_over: int, keep: frozenset = frozenset()) -> tuple[dict, list[str]] | None:
    """Greedily apply the best single edit until the roster is legal apart from
    being short on points. Returns (roster, notes) or None if that isn't reached.
    Lists more than `max_over` points over the limit are left to the model."""
    if not isinstance(roster, dict) or not isinstance(roster.get("units"), list):
        return None
    current = copy.deepcopy(roster)
    validated = validate(current)
    if validated[3]["total_points"] - validated[3]["points_limit"] > max_over:
        return None
    notes: list[str] = []
    for _ in range(MAX_EDITS):
        if not _problems(validated[1]):
            return current, notes
        best = None
        for description, edited in _candidates(current, validated[3], validated[1], unit_lookup, leader_map, keep):
            trial = validate(edited)
            if _score(trial) < _score(validated) and (best is None or _score(trial) < _score(best[2])):
                best = (description, edited, trial)
        if best is None:
            return None
        description, current, validated = best
        notes.append(description)
    return (current, notes) if not _problems(validated[1]) else None
