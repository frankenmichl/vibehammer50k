"""What the model reads: the system and user prompt (kept within the local
model's context budget), and the feedback after an attempt that wasn't legal."""
import json

from config import OLLAMA_NUM_CTX
from roster_check import battle_size_for, detachment_budget, enhancement_limit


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


def miscounts(answer: dict | None, result: dict) -> list[str]:
    """Where the model's own points ("points" per unit, "total_points") differ
    from the real ones, so it sees why it stopped short."""
    if not isinstance(answer, dict):
        return []
    claimed = {}
    for entry in answer.get("units") or []:
        if isinstance(entry, dict) and isinstance(entry.get("points"), (int, float)):
            claimed.setdefault((str(entry.get("unit_id")), entry.get("models")), []).append(int(entry["points"]))
    lines = []
    for u in result.get("units") or []:
        said = claimed.get((u["unit_id"], u["models"])) or []
        if said:
            value = said.pop(0)
            if value != u["points"]:
                lines.append(f"- {u['models']}x {u['unit_id']}: you counted {value}, it costs {u['points']}")
    total = answer.get("total_points")
    if isinstance(total, (int, float)) and int(total) != result.get("total_points"):
        lines.append(f"- total: you counted {int(total)}, the real total is {result.get('total_points')}")
    return lines


def retry_feedback(errors: list[str], result: dict, unit_lookup: dict, staples: list[str] | None = None,
                   answer: dict | None = None) -> str:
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

        wrong = miscounts(answer, result)
        if wrong:
            lines.append("\nYOUR COUNT was off (use the points from the candidate lines, for the squad size):")
            lines += wrong[:8]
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
    pct = lambda x: f"{round(x * 100)}%"  # noqa: E731

    # Structured statistics (meta format v2) where the briefing has them: which
    # detachments win and what goes into them, and how common each unit is.
    stats = []
    for d in (meta.get("detachments") or [])[:3]:
        if not fits(d["name"]):
            continue
        facts = [f"{d['dp']} DP" if d.get("dp") else "", f"in {pct(d['share'])} of lists" if d.get("share") else "",
                 f"{pct(d['win_rate'])} wins" if d.get("win_rate") else ""]
        line = f"{d['name']} ({', '.join(f for f in facts if f)})" if any(facts) else d["name"]
        if d.get("staples"):
            line += ": usually with " + ", ".join(d["staples"][:8])
        stats.append(line)
    units = [u for u in meta.get("units") or [] if u.get("name")][:12]
    if units:
        stats.append("Most-taken units (share of winning lists): "
                     + ", ".join(u["name"] + (f" {pct(u['share'])}" if u.get("share") else "") for u in units))

    meta_block = ""
    if preferred or meta.get("core_combos") or stats:
        meta_block = "\nCOMPETITIVE META BRIEFING:\n"
        if stats:
            meta_block += "- Tournament statistics:\n  * " + "\n  * ".join(stats) + "\n"
        if preferred and not meta.get("detachments"):
            meta_block += "- Proven Detachments: " + "; ".join(preferred) + "\n"
        combos = [c for c in meta.get("core_combos", []) if not (units and c.startswith("Most-taken units"))]
        if combos:
            meta_block += "- High-performing Meta Synergies:\n  * " + "\n  * ".join(combos) + "\n"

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
e. Count as you go: give every unit its "points" (from its candidate line, for the size you chose) and its "running_total": the previous unit's running_total plus this unit's points. A {points_limit}-point list usually has {points_limit // 200}-{points_limit // 130} units. Keep adding units until the running_total is between {int(points_limit * 0.96)} and {points_limit}; "total_points" is the last running_total.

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
      "attached_to": null,
      "points": 190,
      "running_total": 905
    }}
  ],
  "total_points": {int(points_limit * 0.98)}
}}"""

    user_prompt = (
        f"Opponent: {opponent_faction}\n"
        f"Opponent Notes: {_shorten(opponent_notes, MAX_OPPONENT_CHARS) or 'Standard competitive tournament all-comers meta'}\n"
        f"Build a FULL {points_limit}-point competitive roster with recommended wargear and enhancements.\n\n"
        f"CANDIDATE UNITS:\n" + "\n".join(prompt_candidates)
    )
    return system_prompt, user_prompt


# A local model's context (OLLAMA_NUM_CTX tokens) must hold the prompt, the answer
# (up to 4096 tokens) and, on a retry, the previous answer plus feedback (about
# 4500). Beyond that Ollama silently drops the start of the conversation, rules
# included; a 2000-point Space Marine prompt measured 21,400 tokens and the
# model built lists of 800-1600 points. About 2.66 characters per token; the
# rest of the prompt (rules, detachments, briefing) takes about 12,000 characters.
def candidate_budget(context_tokens: int) -> int:
    """Characters of candidate lines that fit a context of this many tokens."""
    return max(20000, int((context_tokens - 8600) * 2.66) - 12000)


CANDIDATE_BUDGET_CHARS = candidate_budget(OLLAMA_NUM_CTX)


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
