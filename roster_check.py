"""Checking and pricing a roster: points, squad sizes, copies, detachments,
enhancements, leaders, warlord, collection stock and wargear, then the
wh40kdc rules engine. Shared by the AI list builder and the list editor."""
import difflib
import json
import re

from factions import dataset, rules_faction, unit_faction
from inventory import describe_builds, models_for_loadout, unit_builds
from wargear import complete_wargear, interpret_loadout, standard_wargear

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


def _attachment_role(unit_id: str, faction_id: str) -> str:
    """"leader" or "support" (Support characters may join a unit that has a Leader)."""
    try:
        return dataset().effective_attachment_role(unit_id, faction_id=rules_faction(faction_id)) or "leader"
    except Exception:
        return "leader"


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


def roster_from_result(result: dict) -> dict:
    """A checked result back into the roster it came from (as the model or the
    editor writes it), to change it and check it again."""
    return {
        "detachments": [d["name"] for d in result.get("detachments") or []],
        "strategy": result.get("strategy", ""),
        "units": [{
            "unit_id": u["unit_id"], "models": u["models"], "is_warlord": bool(u.get("is_warlord")),
            "enhancement": (u.get("enhancement") or {}).get("name"), "attached_to": u.get("attached_to"),
            "loadout": u.get("loadout") or "", "role": u.get("role") or "",
            "wargear": ((u.get("wargear") or {}).get("choices") or None),
        } for u in result.get("units") or []],
    }
