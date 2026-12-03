import difflib
import json
import re

from fastapi import HTTPException

from autofill import autofill, meta_ranking, meta_staples, only_short_on_points
from database import (
    fetch_detachments_for_faction,
    fetch_enhancements_for_faction,
    fetch_leader_attachments,
    fetch_units_for_faction,
)
from factions import allows_unit, dataset, is_chapter_army, label, name_of, rules_faction, section_of, unit_faction
from wargear import complete_wargear, interpret_loadout, options_line, standard_wargear
from llm import LLMError, extract_json, make_chat
from repair import fix_roster
from inventory import describe_builds, get_notebook, load_inventory, models_for_loadout, unit_builds
from config import OLLAMA_NUM_CTX
from meta import get_faction_meta, load_meta_guides

MAX_ATTEMPTS = 4
# A legal 2000-point answer is 3-7k characters; anything far longer is a runaway.
MAX_ECHO_CHARS = 12000
# The app trims lists at most this far over the limit itself (10% = 200 of 2000 pts).
MAX_OVERSHOOT_FIX = 0.10
# Let the code add the missing points once the model is at most this far short.
AUTOFILL_MAX_GAP = 0.25
INVENTORY_MODES = ("battle_ready", "built", "owned", "shopping")

# wh40kdc rule codes that duplicate checks we already do ourselves (against the
# user's points limit, with clearer wording for the LLM).
IGNORED_RULE_CODES = {
    "points-over-limit",
    "detachment-points-over",
    "enhancement-limit-exceeded",
    "no-warlord",
}


_dataset = dataset  # the cached wh40kdc dataset (factions.py)


def enhancement_key(name: str) -> str:
    """Match enhancement names loosely: models drop suffixes like "(Upgrade)"
    and swap curly for straight apostrophes."""
    key = name.lower().replace("\u2019", "'").replace("\u2018", "'")
    key = re.sub(r"\s*\([^)]*\)\s*$", "", key)
    return " ".join(key.split())


def resolve_unit_id(raw: str, unit_lookup: dict) -> str | None:
    """Map a model's unit reference to a candidate id: exact id, a unit name
    instead of the id, or a near-miss spelling ("lokust-lord" -> "lokhust-lord").
    Distinct units stay distinct: "poxwalkers-typhus" is not "poxwalkers"."""
    raw = str(raw or "").strip()
    if raw in unit_lookup:
        return raw
    key = re.sub(r"[\s_]+", "-", raw.lower())
    if key in unit_lookup:
        return key
    by_name = {re.sub(r"[\s_]+", "-", u["name"].lower()): uid for uid, u in unit_lookup.items()}
    if key in by_name:
        return by_name[key]
    close = difflib.get_close_matches(key, list(unit_lookup), n=2, cutoff=0.88)
    # Only accept an unambiguous near miss.
    if len(close) == 1 or (len(close) == 2 and
                           difflib.SequenceMatcher(None, key, close[0]).ratio()
                           - difflib.SequenceMatcher(None, key, close[1]).ratio() > 0.05):
        return close[0]
    return None


def offered_dispositions(detachments: list[dict]) -> list[str]:
    """Force Dispositions offered by any of the detachments, in their order."""
    return list(dict.fromkeys(fd for d in detachments for fd in d.get("force_dispositions") or []))


def battle_size_for(points_limit: int) -> str:
    return "incursion" if points_limit <= 1000 else "strike-force"


def detachment_budget(battle_size: str) -> int:
    return 2 if battle_size == "incursion" else 3


def enhancement_limit(battle_size: str) -> int:
    return 2 if battle_size == "incursion" else 4


def _as_int(value) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "1", "yes")


def _as_list(value) -> list:
    if value is None or value == "":
        return []
    return value if isinstance(value, list) else [value]


def available_models(models: dict, inventory_mode: str) -> int:
    ready = models.get("battle_ready", 0)
    built = models.get("built", 0)
    owned = models.get("owned", 0)
    if inventory_mode == "battle_ready":
        return ready
    if inventory_mode == "built":
        return ready + built
    if inventory_mode == "owned":
        return ready + built + owned
    return 9999


def _rule_violations(
    faction_id: str,
    battle_size: str,
    force_disposition: str | None,
    detachment_ids: list[str],
    units: list[dict],
) -> tuple[list[str], list[str]]:
    """Army-construction rules (unit limits, warlord, enhancements, leaders,
    detachment points) from the wh40kdc validator. Each unit is checked with its
    default loadout because the LLM only describes wargear as free text."""
    from wh40kdc.data.roster import validate_roster_core

    ds = _dataset()
    spec_units = []
    for u in units:
        # Chapters have no units of their own: they live under Adeptus Astartes.
        view = ds.units.get_in_faction(u["unit_id"], faction_id) or \
            ds.units.get_in_faction(u["unit_id"], unit_faction(faction_id))
        counts = {}
        if u.get("wargear"):
            counts = dict(u["wargear"]["counts"])   # chosen in the editor
        elif view is not None:
            base = ds.loadout_of(view.raw).base(u["models"])
            counts = dict(base) if base else {}
        spec_units.append({
            "unit_id": u["unit_id"],
            "model_count": u["models"],
            "is_warlord": u["is_warlord"],
            "enhancement_id": (u.get("enhancement") or {}).get("id"),
            "leader_bodyguard_id": u.get("attached_to"),
            "counts": counts,
        })

    result = validate_roster_core(
        {
            "faction_id": faction_id,
            "battle_size": battle_size,
            "force_disposition": force_disposition,
            "detachment_ids": detachment_ids,
            "units": spec_units,
        },
        ds,
    )

    errors, warnings = [], []
    for v in result.get("army", []):
        if v.get("code") in IGNORED_RULE_CODES:
            continue
        idx = v.get("unitIndex")
        prefix = f"'{units[idx]['name']}': " if isinstance(idx, int) and 0 <= idx < len(units) else ""
        unit = units[idx] if isinstance(idx, int) and 0 <= idx < len(units) else None
        enh = (unit or {}).get("enhancement") or {}
        if v.get("code") == "enhancement-keyword-mismatch" and enh:
            # The engine's message only has ids; say who may take it instead.
            who = f": only {enh['restrictions']} can take it" if enh.get("restrictions") else ""
            msg = f"'{unit['name']}' can't take the enhancement '{enh['name']}'{who}."
        else:
            msg = f"{prefix}{v.get('message', v.get('code'))} [{v.get('code')}]"
        (errors if v.get("severity") == "error" else warnings).append(msg)
    return errors, warnings


def validate_and_price_roster(
    roster_json,
    faction_id: str,
    unit_lookup: dict,
    detachments: list[dict],
    enhancements: list[dict],
    inv_full_lookup: dict,
    points_limit: int,
    inventory_mode: str,
    total_available_pool_points: int,
    leader_map: dict[str, list[str]] | None = None,
    disposition_choice: str | None = None,
) -> tuple[bool, list[str], list[str], dict]:
    errors: list[str] = []
    warnings: list[str] = []
    battle_size = battle_size_for(points_limit)

    empty = {
        "detachments": [],
        "force_disposition": None,
        "strategy": "",
        "total_points": 0,
        "points_limit": points_limit,
        "target_min": None,
        "battle_size": battle_size,
        "units": [],
        "gaps": [],
    }
    if not isinstance(roster_json, dict):
        return False, ["The response must be a single JSON object matching the schema."], [], empty

    # --- Detachments ---------------------------------------------------------
    det_by_name = {d["name"].lower(): d for d in detachments}
    det_by_id = {d["id"]: d for d in detachments}
    chosen_dets = []
    for raw in _as_list(roster_json.get("detachments", roster_json.get("detachment"))):
        key = str(raw).strip()
        det = det_by_name.get(key.lower()) or det_by_id.get(key)
        if det is None:
            errors.append(
                f"Unknown detachment '{key}'. Choose from: {', '.join(d['name'] for d in detachments)}."
            )
        elif det not in chosen_dets:
            chosen_dets.append(det)
    if detachments and not chosen_dets and not errors:
        errors.append("No detachment chosen. Set 'detachments' to a list of detachment names.")

    dp_used = sum(d["detachment_points"] or 0 for d in chosen_dets)
    budget = detachment_budget(battle_size)
    if dp_used > budget:
        errors.append(f"Detachments cost {dp_used} DP but the {battle_size} budget is {budget} DP.")

    # The Force Disposition must be offered by at least one chosen detachment
    # (wh40kdc: "disposition-invalid" otherwise); the player may pick which.
    offered = offered_dispositions(chosen_dets)
    force_disposition = disposition_choice if disposition_choice in offered else (offered[0] if offered else None)

    chosen_det_ids = {d["id"] for d in chosen_dets}
    enh_by_name: dict[str, list[dict]] = {}
    for e in enhancements:
        enh_by_name.setdefault(enhancement_key(e["name"]), []).append(e)

    # --- Units ---------------------------------------------------------------
    raw_units = roster_json.get("units")
    if not isinstance(raw_units, list) or not raw_units:
        errors.append("The roster contains no units ('units' must be a non-empty array).")
        raw_units = []

    total_points = 0
    unit_counts: dict[str, int] = {}
    used_models: dict[str, int] = {}
    priced_units = []
    warlords = 0
    enh_count = 0
    pending_attachments = []

    for entry in raw_units:
        if not isinstance(entry, dict):
            errors.append(f"Each unit must be a JSON object, got: {json.dumps(entry)[:80]}")
            continue
        raw_id = str(entry.get("unit_id", "")).strip()
        u_id = resolve_unit_id(raw_id, unit_lookup)
        if u_id is None:
            errors.append(f"Unknown unit_id '{raw_id}'. Use exact IDs from the candidate list.")
            continue

        db_unit = unit_lookup[u_id]
        name = db_unit["name"]
        opts = db_unit["point_options"]

        requested_models = _as_int(entry.get("models"))
        if requested_models is None or requested_models <= 0:
            errors.append(f"'{name}': 'models' must be a positive integer, got {entry.get('models')!r}.")
            continue

        unit_counts[u_id] = unit_counts.get(u_id, 0) + 1
        copy_num = unit_counts[u_id]

        size_opts = [o for o in opts if o["models_min"] <= requested_models <= o["models"]]
        if not size_opts:
            sizes = sorted({(o["models_min"], o["models"]) for o in opts})
            allowed = ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in sizes)
            errors.append(f"Invalid squad size for '{name}' ({requested_models} models). Allowed: {allowed}.")
            continue
        matched_opt = next(
            (o for o in size_opts if o["unit_count_min"] <= copy_num <= o["unit_count_max"]), None
        )
        if matched_opt is None:
            errors.append(f"Too many copies of '{name}': copy #{copy_num} has no points entry.")
            continue

        pts = matched_opt["points"]
        is_warlord = _as_bool(entry.get("is_warlord", False))
        warlords += is_warlord
        loadout = str(entry.get("loadout") or "").strip()

        # Wargear chosen in the editor: complete it to a legal loadout (the free
        # text from the model stays as it is, unchecked).
        wargear = None
        written = loadout          # what the model (or player) wrote, for the builds check
        choices = entry.get("wargear")
        if isinstance(choices, dict) and choices:
            clean = {str(k): n for k, v in choices.items() if (n := _as_int(v)) is not None and n >= 0}
            wargear, reasons = complete_wargear(faction_id, u_id, requested_models, clean)
            if wargear is None:
                errors.append(f"'{name}': this wargear isn't possible ({'; '.join(reasons)}).")
            else:
                loadout = written = wargear["summary"]
        else:
            # Free text (from the model): read it against the unit's options and
            # complete it to a legal loadout. No text (units added by autofill) or
            # only fixed weapons: the standard loadout.
            wargear = interpret_loadout(faction_id, u_id, requested_models, loadout) if loadout else None
            for mix in (wargear or {}).get("mixed") or []:
                warnings.append(_mixed_hint(name, requested_models, pts, opts, mix))
            if wargear is None:
                # Only fixed weapons named (or nothing readable): the standard loadout.
                wargear = standard_wargear(faction_id, u_id, requested_models)
            if wargear is not None:
                loadout = wargear["summary"]

        # Enhancement on this unit
        enhancement = None
        enh_name = str(entry.get("enhancement") or "").strip()
        if enh_name and enh_name.lower() not in ("none", "null"):
            candidates = enh_by_name.get(enhancement_key(enh_name), [])
            matched = next((e for e in candidates if e["detachment_id"] in chosen_det_ids), None)
            if matched:
                enhancement = matched
                enh_count += 1
                pts += matched["points"]
            elif candidates:
                errors.append(
                    f"Enhancement '{enh_name}' belongs to {candidates[0]['detachment']}, which is not one of your detachments."
                )
            else:
                errors.append(f"Unknown enhancement '{enh_name}'. Choose only from the listed enhancements.")

        # Built models can only use what is glued on (magnetized ones anything).
        inv_entry = inv_full_lookup.get(u_id, {})
        builds = unit_builds(inv_entry)
        if inventory_mode in ("battle_ready", "built") and builds and written:
            built_models = available_models(inv_entry.get("models", {}), inventory_mode)
            fitting = models_for_loadout(builds, built_models, written)
            if requested_models > fitting:
                errors.append(
                    f"'{name}' loadout '{written}': only {fitting} built model(s) can carry it "
                    f"(builds: {describe_builds(builds)}), but {requested_models} requested."
                )

        total_points += pts
        used_models[u_id] = used_models.get(u_id, 0) + requested_models
        attached_to = str(entry.get("attached_to") or "").strip() or None
        if attached_to and attached_to.lower() in ("none", "null"):
            attached_to = None
        if attached_to:
            attached_to = resolve_unit_id(attached_to, unit_lookup) or attached_to
            pending_attachments.append((len(priced_units), attached_to))
        priced_units.append({
            "unit_id": u_id,
            "name": name,
            "models": requested_models,
            "points": pts,
            "is_warlord": is_warlord,
            "loadout": loadout,
            "wargear": wargear,
            "role": str(entry.get("role") or ""),
            "enhancement": (
                {"id": enhancement["id"], "name": enhancement["name"], "points": enhancement["points"],
                 "restrictions": enhancement.get("restrictions", "")}
                if enhancement else None
            ),
            "attached_to": None,
            "attached_to_name": None,
            "auto": entry.get("_auto"),  # set by autofill: added / upsized / enhancement
        })

    # Models often put "attached_to" on the led unit, pointing at its leader.
    # When the leader can lead that unit, turn it around instead of failing; a
    # second unit pointing at an already-attached leader just stays unled.
    if leader_map:
        fixed = []
        leading = {i for i, _ in pending_attachments}
        for idx, target_id in pending_attachments:
            uid = priced_units[idx]["unit_id"]
            reversed_ = target_id not in leader_map.get(uid, []) and uid in leader_map.get(target_id, [])
            if not reversed_:
                fixed.append((idx, target_id))
                continue
            leader_idx = next((i for i, u in enumerate(priced_units)
                               if u["unit_id"] == target_id and i not in leading), None)
            # Written both ways (leader -> unit and unit -> leader): the pair is
            # already there, nothing to report.
            already = any(priced_units[i]["unit_id"] == target_id and t == uid for i, t in pending_attachments)
            if leader_idx is None and already:
                continue
            if leader_idx is None:
                warnings.append(
                    f"Ignored 'attached_to' on '{priced_units[idx]['name']}': it pointed at its leader "
                    f"'{target_id}', which already leads another unit."
                )
                continue
            # Models often write the attachment the wrong way round; the
            # intent is clear, so fix it silently (the result shows who leads whom).
            leading.add(leader_idx)
            fixed.append((leader_idx, uid))
        pending_attachments = fixed

    # Leader attachments refer to unit ids. A bodyguard unit takes one Leader and
    # one Support character (the rules engine checks the combination).
    taken = set()
    for leader_idx, target_id in pending_attachments:
        role = _attachment_role(priced_units[leader_idx]["unit_id"], faction_id)
        target_idx = next(
            (i for i, u in enumerate(priced_units)
             if u["unit_id"] == target_id and i != leader_idx and (i, role) not in taken),
            None,
        )
        if target_idx is None:
            errors.append(
                f"'{priced_units[leader_idx]['name']}' is attached to '{target_id}', which is not a (free) unit in the roster."
            )
            continue
        taken.add((target_idx, role))
        priced_units[leader_idx]["attached_to"] = target_id
        priced_units[leader_idx]["attached_to_name"] = priced_units[target_idx]["name"]

    if raw_units and warlords == 0:
        errors.append("Missing a Warlord: set 'is_warlord': true on exactly one CHARACTER.")
    if enh_count > enhancement_limit(battle_size):
        errors.append(f"Too many enhancements: {enh_count} (max {enhancement_limit(battle_size)} at {battle_size}).")

    if total_points > points_limit:
        errors.append(
            f"Points limit exceeded: {total_points} / {points_limit} pts ({total_points - points_limit} pts over)."
        )
    target_min = min(int(points_limit * 0.96), int(total_available_pool_points * 0.90))
    if priced_units and total_points < target_min:
        errors.append(
            f"Roster is under-strength at {total_points} / {points_limit} pts. "
            f"Add units or Enhancements until total points are between {target_min} and {points_limit}."
        )

    # --- Collection stock & hobby gaps ----------------------------------------
    hobby_gaps = []
    for u_id, needed in used_models.items():
        db_unit = unit_lookup[u_id]
        models = inv_full_lookup.get(u_id, {}).get("models", {})
        ready = models.get("battle_ready", 0)
        built = models.get("built", 0)
        owned = models.get("owned", 0)
        available = available_models(models, inventory_mode)

        if inventory_mode != "shopping" and needed > available:
            errors.append(
                f"Insufficient models for '{db_unit['name']}' in '{inventory_mode}' mode: need {needed}, available {available}."
            )
        if needed > ready:
            hobby_gaps.append({
                "name": db_unit["name"],
                "needed": needed,
                "battle_ready": ready,
                "to_paint": max(0, min(needed, ready + built) - ready),
                "to_build": max(0, min(needed, ready + built + owned) - (ready + built)),
                "to_buy": max(0, needed - (ready + built + owned)),
            })

    # --- Official army-construction rules ------------------------------------
    if priced_units and chosen_dets:
        try:
            rule_errors, rule_warnings = _rule_violations(
                faction_id, battle_size, force_disposition,
                [d["id"] for d in chosen_dets], priced_units,
            )
            errors.extend(e for e in rule_errors if e not in errors)
            warnings.extend(rule_warnings)
        except Exception as exc:  # never let the rules engine break list building
            warnings.append(f"Rules check skipped (wh40kdc error: {exc}).")

    return (
        len(errors) == 0,
        errors,
        warnings,
        {
            "detachments": [
                {"name": d["name"], "detachment_points": d["detachment_points"]} for d in chosen_dets
            ],
            "force_disposition": force_disposition,
            "strategy": str(roster_json.get("strategy") or ""),
            "total_points": total_points,
            "points_limit": points_limit,
            "target_min": target_min,
            "battle_size": battle_size,
            "units": priced_units,
            "gaps": hobby_gaps,
        },
    )


def point_suggestions(result: dict, unit_lookup: dict, staples: list[str], gap: int, max_items: int = 10) -> list[str]:
    """Concrete ways to fill a points gap, computed by the app: bigger squads for
    units already in the list, then proven (meta) units not in it yet. Without
    them, a model told "add 1210 pts" padded with the cheapest unit (50 Drop Pods)."""
    out, budget = [], gap
    units = result.get("units") or []
    for u in units:
        opts = [o for o in unit_lookup.get(u["unit_id"], {}).get("point_options") or [] if o.get("unit_count_min", 1) <= 1]
        bigger = sorted((o for o in opts if o["models"] > u["models"] and o["points"] > u["points"]),
                        key=lambda o: o["points"])
        if bigger and bigger[0]["points"] - u["points"] <= budget:
            extra = bigger[0]["points"] - u["points"]
            out.append(f"{u['unit_id']}: {u['models']} -> {bigger[0]['models']} models (+{extra} pts)")
            budget -= extra
    present = {u["unit_id"] for u in units}
    # Proven units, the bigger ones first while the gap is big (fewer, stronger units).
    def biggest(uid):
        return max((o["points"] for o in unit_lookup.get(uid, {}).get("point_options") or []), default=0)
    for uid in sorted(staples[:20], key=lambda uid: -biggest(uid)):
        if len(out) >= max_items or budget <= 0:
            break
        unit = unit_lookup.get(uid)
        if not unit or uid in present:
            continue
        opts = sorted((o for o in unit.get("point_options") or [] if o.get("unit_count_min", 1) <= 1
                       and o["points"] <= budget), key=lambda o: -o["points"])
        if opts:
            out.append(f"add {opts[0]['models']}x {uid} (+{opts[0]['points']} pts)")
            budget -= opts[0]["points"]
    return out[:max_items]


def retry_feedback(errors: list[str], result: dict, unit_lookup: dict, staples: list[str] | None = None) -> str:
    """Tell the model what is wrong *and* where it stands, so it can fix the
    list instead of resubmitting it (it otherwise tends to repeat itself)."""
    lines = ["Your roster has validation issues:"]
    lines += [f"- {e}" for e in errors]

    units = result.get("units") or []
    total, limit = result.get("total_points", 0), result.get("points_limit", 0)
    target_min = result.get("target_min") or limit
    if units:
        lines.append(f"\nYour current roster as priced by the validator ({total} / {limit} pts):")
        for u in units:
            tags = []
            if u["is_warlord"]:
                tags.append("WARLORD")
            if u.get("enhancement"):
                tags.append(f"enhancement {u['enhancement']['name']} +{u['enhancement']['points']}")
            if u.get("attached_to"):
                tags.append(f"leading {u['attached_to']}")
            tag_str = f" [{', '.join(tags)}]" if tags else ""
            lines.append(f"- {u['models']}x {u['unit_id']} = {u['points']} pts{tag_str}")

        if total < target_min:
            lines.append(
                f"\nPOINTS: add {target_min - total} to {limit - total} pts of units or enhancements "
                f"(keep the units above, ADD new ones or bigger squads)."
            )
            ideas = point_suggestions(result, unit_lookup, staples or [], limit - total)
            if ideas:
                lines.append("These fit (points checked by the app), pick from them:")
                lines += [f"- {i}" for i in ideas]
            lines.append("Never repeat a cheap unit to fill points; at most 3 of the same datasheet.")
        elif total > limit:
            lines.append(f"\nPOINTS: remove at least {total - limit} pts.")

        in_roster = {u["unit_id"] for u in units}
        eligible = [uid for uid in in_roster if unit_lookup.get(uid, {}).get("warlord_eligible")]
        if any("[leader-attachment-illegal]" in e for e in errors):
            lines.append(
                "LEADERS: 'attached_to' belongs on the LEADER (a CHARACTER) and must name a unit from its "
                "'Can lead' list; remove 'attached_to' from units that are being led."
            )
        if any("arlord" in e for e in errors):
            if eligible:
                lines.append(f"WARLORD: set is_warlord on exactly one of: {', '.join(sorted(eligible))}.")
            else:
                lines.append("WARLORD: none of your units can be Warlord; add a unit marked 'Warlord-eligible'.")

    lines.append(
        f"\nReturn the complete corrected JSON roster (between {target_min} and {limit} pts) and nothing else."
    )
    return "\n".join(lines)


def _build_prompts(
    faction_id: str,
    opponent_faction: str,
    opponent_notes: str,
    points_limit: int,
    prompt_candidates: list[str],
    detachments: list[dict],
    enhancements: list[dict],
    meta: dict,
    core_names: list[str] = (),
    fixed_detachments: bool = False,
    player_rules: str = "",
    chapter_note: str = "",
) -> tuple[str, str]:
    battle_size = battle_size_for(points_limit)
    if fixed_detachments:
        detachment_header = ("DETACHMENTS (chosen by the player: use exactly these, "
                             f"set \"detachments\" to {json.dumps([d['name'] for d in detachments])}):")
    else:
        detachment_header = (f"DETACHMENTS (pick one or more whose Detachment Points total at most "
                             f"{detachment_budget(battle_size)} DP):")

    enh_by_det: dict[str, list[dict]] = {}
    for e in enhancements:
        enh_by_det.setdefault(e["detachment_id"], []).append(e)
    det_lines = []
    for d in detachments:
        det_lines.append(
            f"- {d['name']} ({d['detachment_points']} DP) [Force Dispositions: {', '.join(d['force_dispositions']) or '-'}]"
        )
        for e in enh_by_det.get(d["id"], []):
            restr = f" [only: {e['restrictions']}]" if e["restrictions"] else ""
            det_lines.append(f"    * Enhancement: {e['name']} ({e['points']} pts){restr}")

    rules_block = ""
    if player_rules.strip():
        rules_block = (
            "\nPLAYER'S RULES FOR THIS ARMY (always follow them; they outrank the meta briefing):\n"
            + player_rules.strip() + "\n"
        )

    core_block = ""
    if core_names:
        core_block = (
            "\nPLAYER'S CORE (the player starred these units and wants to play them): "
            + ", ".join(core_names)
            + "\nInclude EVERY core unit unless the rules or the points limit make it impossible. "
            "This outranks the meta briefing; use the meta to build the rest of the list around the core.\n"
        )

    # Meta line-ups come from 2000-pt tournaments: leave out those that don't fit
    # this battle size's DP budget (e.g. a 3 DP combo at Incursion), or the model
    # follows the recommendation into an illegal list.
    dp_by_name = {d["name"]: d["detachment_points"] or 0 for d in detachments}
    budget = detachment_budget(battle_size)

    def fits(line: str) -> bool:
        names = [n.strip() for n in line.split(" (")[0].split(" + ")]
        return sum(dp_by_name.get(n, 0) for n in names) <= budget

    preferred = [line for line in meta.get("preferred_detachments", []) if fits(line)]

    meta_block = ""
    if preferred or meta.get("core_combos"):
        meta_block = "\nCOMPETITIVE META BRIEFING:\n"
        if preferred:
            meta_block += "- Proven Detachments: " + "; ".join(preferred) + "\n"
        if meta.get("core_combos"):
            meta_block += "- High-performing Meta Synergies:\n  * " + "\n  * ".join(meta["core_combos"]) + "\n"

    system_prompt = f"""You are an expert Warhammer 40,000 (11th Edition) competitive tournament list builder.
Build an optimized army list for '{faction_id}' to defeat '{opponent_faction}'.
Battle size: {battle_size}. Points limit: {points_limit} pts (aim for {int(points_limit * 0.96)}-{points_limit} pts).
{rules_block}{core_block}{meta_block}{chapter_note}
{detachment_header}
{chr(10).join(det_lines) or '- (none available)'}

HOW TO BUILD (in this order):
a. Start from the player's core (if any), then the proven meta units.
b. Check the list covers every job: anti-tank, anti-infantry, objective holders, action/scoring units, screening; fill gaps first.
c. Every Leader leads a unit it can lead. Avoid a second copy of a support unit unless the list needs that job twice.
d. Spend the remaining points on upgrades (bigger squads, enhancements) before cheap filler.

STRICT RULES:
1. Use ONLY units from the candidate list with exact `unit_id` values and valid model counts. Usually at most 3 units of the same datasheet: to reach the points, add different units or bigger squads, not more copies.
2. Give every unit a weapon `loadout`: only the options you choose, with how many models take each, using only its listed Options and respecting its Limits (e.g. "max 1, 2 at 6+ models"). Write it like "2x Plasmacyte" or "3x Thunder Hammer + Storm shield, 2x Twin lightning claws"; a weapon without a number means the whole unit takes it ("Tesla carbine"). If a unit lists "Builds", only that many models can carry each glued loadout (magnetized models can carry anything).
3. Enhancements: at most {enhancement_limit(battle_size)}, only from your chosen detachments, only on non-Epic-Hero CHARACTERs, each at most once, one per CHARACTER. Use them to fill leftover points.
4. Exactly ONE unit marked "Warlord-eligible" has "is_warlord": true (a "Supreme Commander" in the list must be the Warlord).
5. A Leader may join a unit listed in its "Can lead". Put "attached_to" on the LEADER's entry, set to the unit_id of the unit it leads (that unit must also be in the roster). Never put "attached_to" on the led unit.
6. Output ONLY valid JSON matching this schema:
{{
  "detachments": ["Exact Detachment Name"],
  "strategy": "Concise 3-4 sentence tactical gameplan explaining how this list counters {opponent_faction}",
  "units": [
    {{
      "unit_id": "exact_id",
      "models": 6,
      "is_warlord": false,
      "loadout": "Chosen wargear with counts, e.g. 2x Plasmacyte",
      "role": "e.g. Primary Damage Core / Anti-Tank / Scoring",
      "enhancement": null,
      "attached_to": null
    }}
  ]
}}"""

    user_prompt = (
        f"Opponent: {opponent_faction}\n"
        f"Opponent Notes: {_shorten(opponent_notes, MAX_OPPONENT_CHARS) or 'Standard competitive tournament all-comers meta'}\n"
        f"Build a FULL {points_limit}-point competitive roster with recommended wargear and enhancements.\n\n"
        f"CANDIDATE UNITS:\n" + "\n".join(prompt_candidates)
    )
    return system_prompt, user_prompt


class ArmyContext:
    """Everything needed to check and describe a list for one army: its units,
    detachments, enhancements, collection and meta, plus the checks themselves
    (validate, finish, ...). The AI list builder and the manual list editor use
    the same context, so a list is judged the same way however it was made.

    all_units=True (the editor) offers every unit the army may field, not only
    what the collection mode allows; the stock check then reports what's missing.
    """

    def __init__(self, faction_id: str, points_limit: int, inventory_mode: str,
                 detachment_choice: list[str] | None = None, disposition_choice: str | None = None,
                 all_units: bool = False):
        if inventory_mode not in INVENTORY_MODES:
            raise HTTPException(status_code=400, detail=f"Unknown inventory mode '{inventory_mode}'.")

        # A chapter (Blood Angels...) uses the Astartes units and meta but its own
        # detachments and collection, and the rules engine checks it as that chapter.
        units = fetch_units_for_faction(unit_faction(faction_id))
        if not units:
            raise HTTPException(status_code=404, detail="No units found for this faction.")
        # Own armies play with their base's detachments and rules, but keep their
        # own collection and (if saved) meta briefing.
        rules_id = rules_faction(faction_id)
        detachments = fetch_detachments_for_faction(rules_id)
        enhancements = fetch_enhancements_for_faction(rules_id)

        # The player may fix the detachments (and Force Disposition) instead of
        # letting the model pick: then the model only sees those, and they are enforced.
        chosen_names: list[str] = []
        if detachment_choice:
            by_name = {d["name"]: d for d in detachments}
            unknown = [n for n in detachment_choice if n not in by_name]
            if unknown:
                raise HTTPException(status_code=400, detail=f"Unknown detachment(s) for {label(faction_id)}: {', '.join(unknown)}.")
            chosen = [by_name[n] for n in dict.fromkeys(detachment_choice)]
            dp = sum(d["detachment_points"] or 0 for d in chosen)
            budget = detachment_budget(battle_size_for(points_limit))
            if dp > budget:
                raise HTTPException(status_code=400, detail=f"The chosen detachments cost {dp} DP, but {points_limit} pts allow {budget} DP.")
            chosen_names = [d["name"] for d in chosen]
            chosen_ids = {d["id"] for d in chosen}
            prompt_detachments = chosen
            prompt_enhancements = [e for e in enhancements if e["detachment_id"] in chosen_ids]
        else:
            prompt_detachments, prompt_enhancements = detachments, enhancements
        leader_map = fetch_leader_attachments()

        inv = load_inventory()
        faction_inv = inv.get("factions", {}).get(faction_id, {}).get("units", [])
        inv_full_lookup = {u["unit_id"]: u for u in faction_inv}

        meta = get_faction_meta(faction_id)
        avoid_lower = [a.split("(")[0].strip().lower() for a in meta.get("avoid_units", [])]
        names_by_id = {u["unit_id"]: u["name"] for u in units}

        unit_lookup = {}
        candidate_parts: list[dict] = []
        meta_text = json.dumps(meta).lower()
        # A Space Marine chapter without its own meta briefing gets the general
        # Space Marine one, whose proven units are generic: real runs built the
        # same list for Blood Angels, Space Wolves and Iron Hands, without a
        # single chapter unit. Chapter units are marked, kept in full in the
        # prompt, and the model is asked to include some.
        chapter = name_of(rules_faction(faction_id)) if is_chapter_army(faction_id) else None
        guides = load_meta_guides()
        own_meta = faction_id in guides or rules_faction(faction_id) in guides
        chapter_unit_names: list[str] = []
        chapter_ids: set[str] = set()
        # Units the player starred: the core list they want to play.
        core_ids: list[str] = []
        core_unavailable: list[str] = []
        prompt_candidates = []
        total_available_pool_points = 0

        for u in units:
            opts = u["point_options"]
            # Chapter-only units (e.g. Ultramarines) only for that chapter.
            if not opts or not allows_unit(faction_id, u["restricted_to"]):
                continue
            u_id = u["unit_id"]
            inv_entry = inv_full_lookup.get(u_id, {})
            models = inv_entry.get("models", {})
            avail = available_models(models, inventory_mode)
            min_squad = opts[0]["models_min"]

            # Banned units (🚫 in the inventory) are never offered to the AI.
            if not all_units and inv_entry.get("banned"):
                continue
            is_core = bool(inv_entry.get("core")) and not inv_entry.get("banned")
            if not all_units and inventory_mode != "shopping" and avail < min_squad:
                if is_core:
                    core_unavailable.append(u["name"])
                continue
            if not all_units and inventory_mode == "shopping" and not is_core and any(a and a in u["name"].lower() for a in avoid_lower):
                continue
            unit_lookup[u_id] = u
            if is_core:
                core_ids.append(u_id)

            if inventory_mode == "shopping":
                total_available_pool_points = 99999
            else:
                total_available_pool_points += (avail // min_squad) * opts[0]["points"]

            pts_parts = []
            for o in opts:
                size = str(o["models"]) if o["models_min"] == o["models"] else f"{o['models_min']}-{o['models']}"
                copy = f" (from copy #{o['unit_count_min']})" if o["unit_count_min"] > 1 else ""
                pts_parts.append(f"{size} models = {o['points']} pts{copy}")
            owned_total = sum(models.get(k, 0) for k in ("battle_ready", "built", "owned"))
            stock_str = f"Available: {avail}" if inventory_mode != "shopping" else f"Owned: {owned_total}"

            builds = unit_builds(inv_entry)
            if builds and inventory_mode in ("battle_ready", "built"):
                unrecorded = max(0, avail - sum(g["count"] for g in builds))
                extra = f", {unrecorded}x any loadout" if unrecorded else ""
                gear_constraint = f" | Builds (models are glued, loadout must match): {describe_builds(builds)}{extra}"
            else:
                gear_constraint = ""

            leads = [b for b in leader_map.get(u_id, []) if b in names_by_id]   # ids: the names are in the list
            lead_str = f" | Can lead: {', '.join(leads)}" if leads else ""
            note_str = f" | Note: {_shorten(inv_entry['notes'], MAX_UNIT_NOTE_CHARS)}" if inv_entry.get("notes") else ""
            if u.get("supreme_commander"):
                warlord_str = " | Warlord-eligible, Supreme Commander"
            elif u.get("warlord_eligible"):
                warlord_str = " | Warlord-eligible"
            else:
                warlord_str = ""
            stat_str = f" | {u['stats']}" if u["stats"] else ""
            w_str = f" | Weapons: {', '.join(u['weapons'][:6])}" if u["weapons"] else ""
            # What the datasheet allows (e.g. "Limits: Plasmacyte: max 1, 2 at 6+ models").
            opts = options_line(faction_id, u_id)
            w_str += f" | {opts}" if opts else ""

            core_str = "★ PLAYER CORE | " if is_core else ""
            is_chapter_unit = bool(chapter) and u["restricted_to"] == chapter
            if is_chapter_unit:
                core_str += "CHAPTER UNIT | "
                chapter_unit_names.append(u["name"])
                chapter_ids.add(u_id)
            head = (f"- ID: {u_id} | {core_str}{u['name']} | [{u['keywords']}] | {', '.join(pts_parts)} | "
                    f"{stock_str}{gear_constraint}{warlord_str}")
            # Most important first when the prompt must be shortened: the player's
            # core, units the meta briefing names, owned units, then the rest.
            priority = 0 if is_core else 1 if (is_chapter_unit or u["name"].lower() in meta_text) else 2 if owned_total else 3
            candidate_parts.append({
                "full": f"{head}{stat_str}{lead_str}{note_str}{w_str}",
                "short": f"{head}{lead_str}{note_str}" + (f" | {opts}" if opts else ""),
                "priority": priority,
            })
        prompt_candidates = fit_candidates(candidate_parts)
        chapter_ids = frozenset(chapter_ids) if (chapter and not own_meta) else frozenset()
        chapter_note = ""
        if chapter and chapter_unit_names and not own_meta:
            chapter_note = (
                f"\nCHAPTER: The player plays {chapter}. The meta briefing is for Space Marines in general; "
                f"include at least two {chapter} units (marked CHAPTER UNIT, e.g. "
                f"{', '.join(chapter_unit_names[:4])}) so the list plays like {chapter}.\n")

        def validate(roster):
            if chosen_names and isinstance(roster, dict):
                roster = {**roster, "detachments": chosen_names}  # the player's choice wins
            return validate_and_price_roster(
                roster, rules_id, unit_lookup, detachments, enhancements, inv_full_lookup,
                points_limit, inventory_mode, total_available_pool_points, leader_map, disposition_choice,
            )

        # The top-up prefers the player's core, then the faction's most-taken units.
        staples = core_ids + [s for s in meta_staples(meta, unit_lookup) if s not in core_ids]
        avoid_ids = {uid for uid, u in unit_lookup.items()
                     if uid not in core_ids and any(a and a in u["name"].lower() for a in avoid_lower)}

        def missing_core(result):
            present = {u["unit_id"] for u in result.get("units", [])}
            return [c for c in core_ids if c not in present]

        def idle_leaders(result):
            """Leaders that lead nobody although a unit they could lead is in the
            list without a leader, e.g. a lone Lokhust Lord next to his Destroyers."""
            units = result.get("units", [])
            present = {u["unit_id"] for u in units}
            led = {u["attached_to"] for u in units if u.get("attached_to")}
            idle = []
            for u in units:
                if u.get("attached_to"):
                    continue
                options = [b for b in leader_map.get(u["unit_id"], []) if b in present and b not in led]
                if options:
                    idle.append((u["name"], [unit_lookup[b]["name"] for b in options if b in unit_lookup]))
            return idle

        def shortcomings(result):
            """What makes a legal list worse than it should be, as model feedback."""
            issues = []
            missing = missing_core(result)
            if missing:
                names = ", ".join(f"{unit_lookup[c]['name']} ({c})" for c in missing)
                issues.append(f"It leaves out the player's core units: {names}. Include ALL of them "
                              "(drop or shrink other units to make room).")
            for leader, options in idle_leaders(result):
                issues.append(f"{leader} leads no unit, although {' / '.join(options)} is in the list without "
                              "a leader. Attach it (set attached_to on the leader), or replace it with something useful.")
            return issues

        def badness(result):
            return 10 * len(missing_core(result)) + len(idle_leaders(result))

        meta_rank = {name: i + 1 for i, name in enumerate(meta_ranking(meta))}
        preferred_dets = [d.split(" (")[0].strip() for d in meta.get("preferred_detachments", [])]

        def stock_status(result):
            """Where each unit comes from in the collection, copies of a datasheet in turn."""
            used: dict[str, int] = {}
            for u in result.get("units", []):
                m = inv_full_lookup.get(u["unit_id"], {}).get("models", {})
                ready, built, owned = m.get("battle_ready", 0), m.get("built", 0), m.get("owned", 0)
                start = used.get(u["unit_id"], 0)
                end = start + u["models"]
                used[u["unit_id"]] = end
                if end <= ready:
                    u["stock"] = "painted"
                elif end <= ready + built:
                    u["stock"] = "built"
                elif end <= ready + built + owned:
                    u["stock"] = "sprue"
                elif start < ready + built + owned:
                    u["stock"] = "partial"  # some models owned, the rest still to buy
                else:
                    u["stock"] = "buy"

        def explain(result):
            """Facts the app knows for sure, shown next to the model's own reasons."""
            units = result.get("units", [])
            for u in units:
                u["core"] = u["unit_id"] in core_ids
                u["meta_rank"] = meta_rank.get(u["name"])
                # The GW app's section, so lists show characters first like the app.
                u["section"] = section_of((unit_lookup.get(u["unit_id"]) or {}).get("keywords", ""))
            stock_status(result)
            dets = " + ".join(d["name"] for d in result.get("detachments", []))
            result["detachment_meta_rank"] = preferred_dets.index(dets) + 1 if dets in preferred_dets else None
            result["summary"] = {
                "units": len(units),
                # Each unit counts once: core > added by the app > meta pick > the model's own choice.
                "core": sum(1 for u in units if u["core"]),
                "auto": sum(1 for u in units if u.get("auto") and not u["core"]),
                "meta": sum(1 for u in units if u["meta_rank"] and not u["core"] and not u.get("auto")),
                "other": sum(1 for u in units if not u["core"] and not u.get("auto") and not u["meta_rank"]),
            }

        def finish(result):
            """Mark core units and warn about what the list still lacks."""
            explain(result)
            notes = [f"Core unit {unit_lookup[c]['name']} is not in the list." for c in missing_core(result)]
            notes += [f"Core unit {n} can't be used in '{inventory_mode}' mode: not enough models." for n in core_unavailable]
            notes += [f"{leader} leads no unit, but could lead {' / '.join(options)}."
                      for leader, options in idle_leaders(result)]
            result["warnings"] = notes + list(result.get("warnings") or [])
            return result

        # Expose everything built above (data and the check functions) as attributes.
        for name, value in list(locals().items()):
            if name != "self":
                setattr(self, name, value)


def _attachment_role(unit_id: str, faction_id: str) -> str:
    """"leader" or "support" (Support characters may join a unit that has a Leader)."""
    try:
        return dataset().effective_attachment_role(unit_id, faction_id=rules_faction(faction_id)) or "leader"
    except Exception:
        return "leader"


# A local model's context (OLLAMA_NUM_CTX tokens) must hold the prompt, the answer
# (up to 4096 tokens) and, on a retry, the previous answer plus feedback (about
# 4500). Beyond that Ollama silently drops the start of the conversation, rules
# included; a 2000-point Space Marine prompt measured 21,400 tokens and the
# model built lists of 800-1600 points. About 2.66 characters per token; the
# rest of the prompt (rules, detachments, briefing) takes about 12,000 characters.
CANDIDATE_BUDGET_CHARS = max(20000, int((OLLAMA_NUM_CTX - 8600) * 2.66) - 12000)


# Free text from the player goes into the prompt; keep it from eating the
# context budget (a described opponent list is usually 1,000-2,000 characters).
MAX_OPPONENT_CHARS = 4000
MAX_UNIT_NOTE_CHARS = 300


def _shorten(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit].rstrip() + " … (shortened)"


def fit_candidates(parts: list[dict], budget: int = CANDIDATE_BUDGET_CHARS) -> list[str]:
    """Candidate lines within the budget: least important units first lose
    their stats and weapon profiles (the model knows most units by name)."""
    lines = [p["full"] for p in parts]
    total = sum(map(len, lines))
    order = sorted(range(len(parts)), key=lambda i: -parts[i]["priority"])   # least important first
    for i in order:
        if total <= budget:
            break
        total -= len(lines[i]) - len(parts[i]["short"])
        lines[i] = parts[i]["short"]
    return lines


def _mixed_hint(name: str, models: int, pts: int, opts: list[dict], mix: dict) -> str:
    """'Immortals can't mix Gauss blaster and Tesla carbine: all 10 took Gauss blaster.
    For both, field two squads of 5 (same points).'"""
    named = " and ".join(mix["named"])
    hint = f"'{name}' can't mix {named}: all {models} took {mix['chosen'] or mix['named'][0]}."
    half = models // 2
    halves = [o for o in opts if o["models_min"] <= half <= o["models"] and o["unit_count_min"] <= 1]
    if models % 2 == 0 and halves:
        extra = 2 * halves[0]["points"] - pts
        cost = "same points" if extra == 0 else (f"{extra} pts more" if extra > 0 else f"{-extra} pts less")
        hint += f" For both, field two squads of {half} ({cost})."
    else:
        hint += " For both, field two smaller squads."
    return hint


async def generate_army_list(
    provider: str,
    llm_url: str,
    model: str,
    faction_id: str,
    opponent_faction: str,
    opponent_notes: str,
    points_limit: int,
    inventory_mode: str,
    think: bool = False,
    progress=None,
    detachment_choice: list[str] | None = None,
    disposition_choice: str | None = None,
    use_player_rules: bool = True,
) -> dict:
    """Build a list. `progress`, if given, is called with small dicts describing
    each step ({"step": "writing", "attempt": 2, "chars": 1840, ...}) so a UI can
    show that the model is still working."""
    def report(**event):
        if progress:
            progress(event)

    ctx = ArmyContext(faction_id, points_limit, inventory_mode, detachment_choice, disposition_choice)
    unit_lookup, enhancements, leader_map, meta = ctx.unit_lookup, ctx.enhancements, ctx.leader_map, ctx.meta
    prompt_candidates, core_ids, chosen_names = ctx.prompt_candidates, ctx.core_ids, ctx.chosen_names
    prompt_detachments, prompt_enhancements = ctx.prompt_detachments, ctx.prompt_enhancements

    if not prompt_candidates:
        raise HTTPException(
            status_code=400,
            detail=f"No playable units available in '{inventory_mode}' mode. Switch to 'Owned' or 'Shopping' mode.",
        )

    system_prompt, user_prompt = _build_prompts(
        label(faction_id), label(opponent_faction), opponent_notes, points_limit,
        prompt_candidates, prompt_detachments, prompt_enhancements, meta,
        core_names=[f"{unit_lookup[c]['name']} ({c})" for c in core_ids],
        fixed_detachments=bool(chosen_names),
        player_rules=get_notebook(faction_id).get("ai_rules", "") if use_player_rules else "",
        chapter_note=ctx.chapter_note,
    )
    base_messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    # Only the latest answer and its feedback are sent back: older attempts add
    # nothing, and a long conversation can overflow a local model's context,
    # which then silently drops the system prompt with all the rules.
    history: list[dict] = []

    validate, finish, shortcomings, badness = ctx.validate, ctx.finish, ctx.shortcomings, ctx.badness
    staples, avoid_ids = ctx.staples, ctx.avoid_ids

    def try_autofill(roster, attempt):
        filled = autofill(roster, validate, unit_lookup, enhancements, staples, avoid_ids, ctx.chapter_ids,
                          leader_map)
        if filled is None:
            return None
        ok, errors, warnings, result, notes = filled
        result.update(attempts=attempt, valid=ok, errors=errors, warnings=warnings, autofill=notes)
        return result

    def repair(roster, errors, attempt, max_gap=None):
        """Make a nearly-legal roster legal without another LLM round trip:
        fix leaders, enhancements and small overshoots, then top up missing points."""
        dropped: list[str] = []
        if not only_short_on_points(errors):
            fixed = fix_roster(roster, validate, unit_lookup, leader_map, max_over=int(points_limit * MAX_OVERSHOOT_FIX))
            if fixed is None:
                return None
            roster, edits = fixed
            dropped = [f"Changed by the app: {e}." for e in edits]
        ok, errors, warnings, result = validate(roster)
        if ok:
            result.update(attempts=attempt, valid=True, errors=[], warnings=dropped + warnings, autofill=[])
            return result
        gap = (result["target_min"] or points_limit) - result["total_points"]
        if max_gap is not None and gap > max_gap:
            return None
        filled = try_autofill(roster, attempt)
        if filled:
            filled["warnings"] = dropped + filled["warnings"]
        return filled

    last_errors: list[str] = ["The model never returned valid JSON."]
    last_warnings: list[str] = []
    last_result: dict = {}
    last_roster = None
    # A legal list that leaves out core units; kept while the model gets one more try.
    best_legal: dict | None = None

    report(step="start", candidates=len(prompt_candidates), core=len(core_ids), of=MAX_ATTEMPTS)
    async with make_chat(provider, llm_url, model, think) as llm:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            report(step="asking", attempt=attempt, of=MAX_ATTEMPTS)
            last_report = [0, 0]  # chars written / thinking at the last report

            def on_text(chars, thinking, attempt=attempt, last=last_report):
                # Throttle: a report per ~150 new characters is plenty for a progress line.
                if chars + thinking - sum(last) >= 150:
                    last[:] = [chars, thinking]
                    report(step="writing", attempt=attempt, of=MAX_ATTEMPTS, chars=chars, thinking=thinking)

            try:
                content = await llm.chat(base_messages + history[-2:], on_text=on_text if progress else None)
            except LLMError as e:
                raise HTTPException(status_code=502, detail=str(e))

            try:
                parsed = json.loads(extract_json(content))
            except json.JSONDecodeError:
                report(step="invalid_json", attempt=attempt, chars=len(content))
                # Don't echo a broken answer back: a runaway one (tens of thousands of
                # characters, cut off mid-JSON) would only make the next attempt worse.
                shown = content if len(content) <= MAX_ECHO_CHARS else (
                    f"[{len(content)} characters of invalid JSON omitted]")
                history[:] = [
                    {"role": "assistant", "content": shown},
                    {"role": "user", "content": (
                        f"That was not valid JSON ({len(content)} characters"
                        + (", probably cut off" if len(content) > MAX_ECHO_CHARS else "") + "). "
                        "Respond again with ONLY the JSON roster, kept compact: short strategy and role "
                        "texts, each unit once with its model count."
                    )},
                ]
                continue

            is_valid, errors, warnings, priced_result = validate(parsed)
            # Keep the most complete attempt to show if the model never gets it right.
            if priced_result["units"] or not last_result.get("units"):
                last_errors, last_warnings, last_result, last_roster = errors, warnings, priced_result, parsed

            report(step="checked", attempt=attempt, valid=is_valid, points=priced_result["total_points"],
                   errors=errors[:3], error_count=len(errors))
            legal = None
            if is_valid:
                priced_result.update(attempts=attempt, valid=True, errors=[], warnings=warnings, autofill=[])
                legal = priced_result
            else:
                fixed = repair(parsed, errors, attempt, max_gap=points_limit * AUTOFILL_MAX_GAP)
                if fixed and fixed["valid"]:
                    report(step="repaired", attempt=attempt, added=len(fixed.get("autofill") or []),
                           points=fixed["total_points"])
                    legal = fixed

            if legal:
                issues = shortcomings(legal)
                if not issues:
                    return finish(legal)
                if best_legal is not None or attempt == MAX_ATTEMPTS:
                    # The improvement round is used up: keep whichever legal list is better.
                    better = legal if best_legal is None or badness(legal) <= badness(best_legal) else best_legal
                    return finish(better)
                # Legal but weak (core missing, idle leaders): give the model one more try.
                report(step="improve", attempt=attempt, issues=issues)
                best_legal = legal
                history[:] = [{"role": "assistant", "content": content}]
                history.append({"role": "user", "content": (
                    "The list is legal, but improve it:\n- " + "\n- ".join(issues)
                    + "\nKeep every rule and the points window. Respond with the full JSON roster."
                )})
                continue

            history[:] = [
                {"role": "assistant", "content": content},
                {"role": "user", "content": retry_feedback(errors, priced_result, unit_lookup, staples)},
            ]

    if best_legal is not None:
        return finish(best_legal)
    if last_roster is not None:
        fixed = repair(last_roster, last_errors, MAX_ATTEMPTS)
        if fixed:
            return finish(fixed)

    result = last_result or {
        "detachments": [],
        "force_disposition": None,
        "strategy": "",
        "total_points": 0,
        "points_limit": points_limit,
        "battle_size": battle_size_for(points_limit),
        "units": [],
        "gaps": [],
    }
    result.update(attempts=MAX_ATTEMPTS, valid=False, errors=last_errors, warnings=last_warnings, autofill=[])
    return finish(result)


def _roster_text(roster: dict) -> str:
    """The finished list as the explanation prompt sees it, with the app's own facts."""
    lines = [
        f"Detachments: {' + '.join(d.get('name', '?') for d in roster.get('detachments') or [])}",
        f"Points: {roster.get('total_points')} / {roster.get('points_limit')}",
        "",
    ]
    for i, u in enumerate(roster.get("units") or []):
        tags = []
        if u.get("is_warlord"):
            tags.append("Warlord")
        if u.get("core"):
            tags.append("player's core unit")
        if u.get("meta_rank"):
            tags.append(f"meta #{u['meta_rank']}")
        if u.get("auto"):
            tags.append("added by the app to reach the points")
        if u.get("enhancement"):
            tags.append(f"enhancement {u['enhancement'].get('name')}")
        if u.get("attached_to_name"):
            tags.append(f"leads {u['attached_to_name']}")
        gear = f" - {u['loadout']}" if u.get("loadout") else ""
        tag_str = f" [{'; '.join(tags)}]" if tags else ""
        lines.append(f"{i}. {u.get('models')}x {u.get('name')}{gear} ({u.get('points')} pts){tag_str}")
    return "\n".join(lines)


async def explain_army_list(
    provider: str, llm_url: str, model: str, faction_id: str, opponent_faction: str,
    roster: dict, think: bool = False,
) -> dict:
    """Ask the model, after the fact, why the finished list works and where it is weak."""
    units = roster.get("units") or []
    if not units:
        raise HTTPException(status_code=400, detail="There is no list to explain.")
    meta = get_faction_meta(faction_id)
    meta_lines = [f"Proven detachments: {'; '.join(meta.get('preferred_detachments', []))}"] if meta.get("preferred_detachments") else []
    meta_lines += meta.get("core_combos", [])
    player_rules = get_notebook(faction_id).get("ai_rules", "").strip()
    system = (
        "You are an experienced Warhammer 40,000 (11th Edition) tournament player reviewing an army list. "
        "Be concrete and honest: explain what each unit does in THIS list against the opponent, "
        "and name real weaknesses instead of praising everything. Keep every sentence short."
    )
    user = (
        f"Faction: {label(faction_id)}. Opponent: {label(opponent_faction)}.\n"
        + ("Meta briefing:\n- " + "\n- ".join(meta_lines) + "\n" if meta_lines else "")
        + (f"The player's own rules for this army (judge the list by them too):\n{player_rules}\n" if player_rules else "")
        + f"\nLIST:\n{_roster_text(roster)}\n\n"
        "Respond ONLY with JSON:\n"
        '{"detachment": "one sentence on why these detachments fit (or not)",\n'
        ' "units": [{"index": 0, "why": "one sentence: the job of this unit here"}],\n'
        ' "strengths": ["2-3 short points"],\n'
        ' "weaknesses": ["2-3 short points: what this list struggles with, what you would change"]}\n'
        f"Give one entry in \"units\" for every index 0-{len(units) - 1}."
    )
    async with make_chat(provider, llm_url, model, think) as llm:
        try:
            content = await llm.chat([{"role": "system", "content": system}, {"role": "user", "content": user}])
        except LLMError as e:
            raise HTTPException(status_code=502, detail=str(e))
    try:
        data = json.loads(extract_json(content))
    except json.JSONDecodeError:
        return {"detachment": "", "units": [], "strengths": [], "weaknesses": [], "text": content.strip()}
    if not isinstance(data, dict):
        data = {}

    def str_list(value):
        return [str(x) for x in value] if isinstance(value, list) else []

    whys = []
    for entry in data.get("units") if isinstance(data.get("units"), list) else []:
        if isinstance(entry, dict):
            idx = _as_int(entry.get("index"))
            if idx is not None and 0 <= idx < len(units) and entry.get("why"):
                whys.append({"index": idx, "why": str(entry["why"])})
    return {
        "detachment": str(data.get("detachment") or ""),
        "units": whys,
        "strengths": str_list(data.get("strengths")),
        "weaknesses": str_list(data.get("weaknesses")),
    }
