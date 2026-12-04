"""Building an army list with a model: the army's context (candidates, rules,
collection, meta), the attempt loop with app-side repairs and autofill, and
the explanation of a finished list. Checking a list is in roster_check.py,
what the model reads in prompts.py."""
import json

from fastapi import HTTPException

from autofill import autofill, meta_ranking, meta_staples, only_short_on_points
from database import (fetch_detachments_for_faction, fetch_enhancements_for_faction, fetch_leader_attachments,
                      fetch_units_for_faction)
from factions import allows_unit, is_chapter_army, label, name_of, rules_faction, section_of, unit_faction
from inventory import describe_builds, get_notebook, load_inventory, unit_builds
from llm import LLMError, context_window, extract_json, make_chat
from meta import get_faction_meta, load_meta_guides
from config import OLLAMA_NUM_CTX
from prompts import (MAX_UNIT_NOTE_CHARS, _build_prompts, _shorten, candidate_budget, fit_candidates, miscounts,
                     retry_feedback)
from repair import fix_roster
from roster_check import (_as_int, available_models, battle_size_for, detachment_budget, roster_from_result,
                          validate_and_price_roster)
from wargear import options_line

MAX_ATTEMPTS = 4
# A legal 2000-point answer is 3-7k characters; anything far longer is a runaway.
MAX_ECHO_CHARS = 12000
# The app trims lists at most this far over the limit itself (10% = 200 of 2000 pts).
MAX_OVERSHOOT_FIX = 0.15   # the repair can also leave out a unit, see repair.py
# Let the code add the missing points once the model is at most this far short.
AUTOFILL_MAX_GAP = 0.25
INVENTORY_MODES = ("battle_ready", "built", "owned", "shopping")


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
                 all_units: bool = False, context_tokens: int | None = None):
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
        # The model's context decides how much of the army fits in full
        prompt_candidates = fit_candidates(candidate_parts, candidate_budget(context_tokens or OLLAMA_NUM_CTX))
        # A chapter's own briefing counts only if it is about the chapter: one that
        # names none of its units (e.g. the general one saved under its name) keeps
        # the hint, so editing the briefing doesn't make lists less Blood Angels.
        if chapter and own_meta:
            briefing = json.dumps(guides.get(faction_id) or guides.get(rules_faction(faction_id)) or {}).lower()
            own_meta = any(n.lower() in briefing for n in chapter_unit_names)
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

        def attach_idle(result):
            """Attach characters that lead nobody to a unit in the list they may
            lead, keeping the first attachment the rules check accepts. Cheaper
            than another model round trip (a minute with a local model).
            Returns the (possibly) changed result."""
            if not idle_leaders(result):
                return result
            roster = roster_from_result(result)
            ok, *_ = validate(roster)
            if not ok:
                return result
            notes = []
            for i, u in enumerate(roster["units"]):
                if u.get("attached_to"):
                    continue
                present = [x["unit_id"] for x in roster["units"]]
                led = {x.get("attached_to") for x in roster["units"] if x.get("attached_to")}
                for target in leader_map.get(u["unit_id"], []):
                    if target not in present or target in led:
                        continue
                    trial = json.loads(json.dumps(roster))   # (a local 'copy' shadows the module here)
                    trial["units"][i]["attached_to"] = target
                    t_ok, _, _, t_result = validate(trial)
                    if t_ok:
                        roster = trial
                        notes.append(f"Changed by the app: {unit_lookup[u['unit_id']]['name']} now leads "
                                     f"{unit_lookup[target]['name']}.")
                        break
            if not notes:
                return result
            ok, errors, warnings, fixed = validate(roster)
            fixed.update({k: result[k] for k in ("attempts", "autofill", "strategy") if k in result},
                         valid=ok, errors=errors, warnings=notes + list(result.get("warnings") or []))
            return fixed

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

    ctx = ArmyContext(faction_id, points_limit, inventory_mode, detachment_choice, disposition_choice,
                      context_tokens=context_window(provider, model))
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
    attach_idle = ctx.attach_idle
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
            fixed = fix_roster(roster, validate, unit_lookup, leader_map, max_over=int(points_limit * MAX_OVERSHOOT_FIX),
                               keep=frozenset(core_ids))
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

            claimed = parsed.get("total_points") if isinstance(parsed, dict) else None
            report(step="checked", attempt=attempt, valid=is_valid, points=priced_result["total_points"],
                   claimed=claimed if isinstance(claimed, (int, float)) else None,
                   miscounts=miscounts(parsed, priced_result)[:20],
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
                legal = attach_idle(legal)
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
                {"role": "user", "content": retry_feedback(errors, priced_result, unit_lookup, staples, parsed)},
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
