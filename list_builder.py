import json
import httpx
from fastapi import HTTPException
from database import fetch_enhancements_for_faction, fetch_units_for_faction
from inventory import load_inventory
from meta import get_faction_meta


def validate_and_price_roster(
    roster_json: dict,
    unit_lookup: dict,
    enh_lookup: dict,
    inv_full_lookup: dict,
    points_limit: int,
    inventory_mode: str,
    total_available_pool_points: int,
) -> tuple[bool, list[str], dict]:
    errors = []
    total_points = 0
    has_warlord = False
    unit_counts: dict[str, int] = {}
    used_models: dict[str, int] = {}
    character_units_in_roster: dict[str, dict] = {}
    priced_units = []
    priced_enhancements = []
    hobby_gaps = []

    raw_units = roster_json.get("units", [])
    if not raw_units:
        return False, ["The roster contains no units ('units' array is empty)."], {}

    for entry in raw_units:
        u_id = entry.get("unit_id", "")
        if u_id not in unit_lookup:
            errors.append(f"Unknown unit_id '{u_id}'. Use exact IDs from the candidate list.")
            continue

        db_unit = unit_lookup[u_id]
        name = db_unit["name"]
        keywords = db_unit["keywords"].lower()
        opts = db_unit["point_options"]

        requested_models = int(entry.get("models", 1))
        is_warlord = bool(entry.get("is_warlord", False))
        loadout = str(entry.get("loadout", "")).strip()

        unit_counts[u_id] = unit_counts.get(u_id, 0) + 1
        copy_num = unit_counts[u_id]

        max_copies = 6 if ("battleline" in keywords or "dedicated transport" in keywords) else 3
        if "epic hero" in keywords:
            max_copies = 1
        if copy_num > max_copies:
            errors.append(f"Too many copies of '{name}': {copy_num} (max allowed: {max_copies}).")

        matched_opt = None
        for opt in opts:
            if opt["models_min"] <= requested_models <= opt["models"]:
                if opt["unit_count_min"] <= copy_num <= opt["unit_count_max"]:
                    matched_opt = opt
                    break

        if not matched_opt and opts:
            valid_sizes = sorted(set(o["models"] for o in opts))
            errors.append(
                f"Invalid squad size for '{name}' ({requested_models} models). Allowed sizes: {', '.join(str(s) for s in valid_sizes)}."
            )
            continue

        pts = matched_opt["points"] if matched_opt else 0
        total_points += pts

        is_character = "character" in keywords
        is_epic = "epic hero" in keywords
        if is_character:
            character_units_in_roster[u_id] = {"name": name, "is_epic": is_epic}

        if is_warlord:
            if is_character:
                has_warlord = True
            else:
                errors.append(f"'{name}' does not have the CHARACTER keyword and cannot be Warlord.")

        # Enforce static loadout constraint if unit is not magnetized
        inv_entry = inv_full_lookup.get(u_id, {})
        if inventory_mode in ("battle_ready", "built") and not inv_entry.get("magnetized", False):
            static_weapons = inv_entry.get("built_loadouts", [])
            if static_weapons and loadout:
                if not any(sw.lower() in loadout.lower() for sw in static_weapons):
                    errors.append(
                        f"'{name}' is statically built with [{', '.join(static_weapons)}], cannot equip '{loadout}'."
                    )

        used_models[u_id] = used_models.get(u_id, 0) + requested_models
        priced_units.append({
            "unit_id": u_id,
            "name": name,
            "models": requested_models,
            "points": pts,
            "is_warlord": is_warlord,
            "loadout": loadout,
            "role": entry.get("role", ""),
        })

    # Validate Enhancements
    raw_enhancements = roster_json.get("enhancements", [])
    if len(raw_enhancements) > 3:
        errors.append(f"Too many enhancements: {len(raw_enhancements)} (maximum 3 per army).")

    seen_enh_names = set()
    used_bearers = set()
    for enh_entry in raw_enhancements:
        e_name = str(enh_entry.get("name", "")).strip()
        bearer_id = str(enh_entry.get("bearer_unit_id", "")).strip()
        matched_enh = enh_lookup.get(e_name.lower())

        if not matched_enh:
            errors.append(f"Unknown enhancement '{e_name}'. Choose only from the listed enhancements.")
            continue
        if e_name.lower() in seen_enh_names:
            errors.append(f"Duplicate enhancement '{matched_enh['name']}'. Each enhancement can only be taken once.")
            continue
        if bearer_id not in character_units_in_roster:
            errors.append(f"Enhancement '{matched_enh['name']}' requires a valid CHARACTER in the roster as bearer.")
            continue
        if character_units_in_roster[bearer_id]["is_epic"]:
            errors.append(f"Epic Hero '{character_units_in_roster[bearer_id]['name']}' cannot take enhancements.")
            continue
        if bearer_id in used_bearers:
            errors.append(f"Character '{character_units_in_roster[bearer_id]['name']}' already has an enhancement.")
            continue

        seen_enh_names.add(e_name.lower())
        used_bearers.add(bearer_id)
        total_points += matched_enh["points"]
        priced_enhancements.append({
            "name": matched_enh["name"],
            "bearer_name": character_units_in_roster[bearer_id]["name"],
            "points": matched_enh["points"],
        })

    if not has_warlord:
        errors.append("Missing a valid CHARACTER designated as Warlord ('is_warlord': true).")

    if total_points > points_limit:
        errors.append(
            f"Points limit exceeded: {total_points} / {points_limit} pts ({total_points - points_limit} pts over)."
        )

    target_min = min(int(points_limit * 0.96), int(total_available_pool_points * 0.90))
    if total_points < target_min:
        errors.append(
            f"Roster is under-strength at {total_points} / {points_limit} pts. "
            f"Add units or Enhancements to eligible Characters until total points are between {target_min} and {points_limit}."
        )

    for u_id, needed in used_models.items():
        db_unit = unit_lookup[u_id]
        models = inv_full_lookup.get(u_id, {}).get("models", {"battle_ready": 0, "built": 0, "owned": 0})
        ready = models.get("battle_ready", 0)
        built = models.get("built", 0)
        owned = models.get("owned", 0)

        if inventory_mode == "battle_ready":
            available = ready
        elif inventory_mode == "built":
            available = ready + built
        elif inventory_mode == "owned":
            available = ready + built + owned
        else:
            available = 9999

        if inventory_mode != "shopping" and needed > available:
            errors.append(
                f"Insufficient models for '{db_unit['name']}' in '{inventory_mode}' mode: need {needed}, available {available}."
            )

        if needed > ready:
            still_to_paint = max(0, min(needed, ready + built) - ready)
            still_to_build = max(0, min(needed, ready + built + owned) - (ready + built))
            still_to_buy = max(0, needed - (ready + built + owned))
            hobby_gaps.append({
                "name": db_unit["name"],
                "needed": needed,
                "battle_ready": ready,
                "to_paint": still_to_paint,
                "to_build": still_to_build,
                "to_buy": still_to_buy,
            })

    return (
        len(errors) == 0,
        errors,
        {
            "detachment": roster_json.get("detachment", "Standard Detachment"),
            "strategy": roster_json.get("strategy", ""),
            "total_points": total_points,
            "points_limit": points_limit,
            "units": priced_units,
            "enhancements": priced_enhancements,
            "gaps": hobby_gaps,
        },
    )


async def generate_army_list(
    ollama_url: str,
    model: str,
    faction_id: str,
    opponent_faction: str,
    opponent_notes: str,
    points_limit: int,
    inventory_mode: str,
) -> dict:
    units = fetch_units_for_faction(faction_id)
    if not units:
        raise HTTPException(status_code=404, detail="No units found for this faction.")

    enhancements = fetch_enhancements_for_faction(faction_id)
    enh_lookup = {e["name"].lower(): e for e in enhancements}

    inv = load_inventory()
    faction_inv = inv.get("factions", {}).get(faction_id, {}).get("units", [])
    inv_full_lookup = {u["unit_id"]: u for u in faction_inv}

    meta = get_faction_meta(faction_id)
    avoid_lower = [a.lower() for a in meta.get("avoid_units", [])]

    unit_lookup = {}
    prompt_candidates = []
    total_available_pool_points = 0

    for u in units:
        opts = u["point_options"]
        if not opts:
            continue
        u_id = u["unit_id"]
        unit_lookup[u_id] = u

        inv_entry = inv_full_lookup.get(u_id, {})
        models = inv_entry.get("models", {"battle_ready": 0, "built": 0, "owned": 0})
        ready = models.get("battle_ready", 0)
        built = models.get("built", 0)
        owned = models.get("owned", 0)

        if inventory_mode == "battle_ready":
            avail = ready
        elif inventory_mode == "built":
            avail = ready + built
        elif inventory_mode == "owned":
            avail = ready + built + owned
        else:
            avail = 99

        min_squad = opts[0]["models"]
        if inventory_mode != "shopping" and avail < min_squad:
            continue

        if inventory_mode == "shopping" and any(a.split("(")[0].strip() in u["name"].lower() for a in avoid_lower):
            continue

        if inventory_mode == "shopping":
            total_available_pool_points = 99999
        else:
            total_available_pool_points += (avail // min_squad) * opts[0]["points"]

        pts_parts = [
            f"{o['models']} models = {o['points']} pts" + (f" (from copy #{o['unit_count_min']})" if o["unit_count_min"] > 1 else "")
            for o in opts
        ]
        stock_str = f"Available: {avail}" if inventory_mode != "shopping" else f"Owned: {ready + built + owned}"

        if inv_entry.get("magnetized"):
            gear_constraint = " | Build: Magnetized (all weapons available)"
        elif inv_entry.get("built_loadouts") and inventory_mode in ("battle_ready", "built"):
            gear_constraint = f" | Build: STATIC ONLY [{', '.join(inv_entry['built_loadouts'])}]"
        else:
            gear_constraint = ""

        note_str = f" | Note: {inv_entry['notes']}" if inv_entry.get("notes") else ""
        w_str = f" | Weapons: {', '.join(u['weapons'][:5])}" if u["weapons"] else ""

        prompt_candidates.append(
            f"- ID: {u_id} | {u['name']} | [{u['keywords']}] | {', '.join(pts_parts)} | {stock_str}{gear_constraint}{note_str}{w_str}"
        )

    if not prompt_candidates:
        raise HTTPException(
            status_code=400,
            detail=f"No playable units available in '{inventory_mode}' mode. Switch to 'Owned' or 'Shopping' mode.",
        )

    enh_block = ""
    if enhancements:
        enh_lines = [f"- {e['name']} ({e['points']} pts) [Detachment: {e['detachment'] or 'Any'}]" for e in enhancements]
        enh_block = (
            "\nAVAILABLE ENHANCEMENTS (max 3 total, 1 per non-Epic-Hero CHARACTER, great for filling remaining 15-80 pts):\n"
            + "\n".join(enh_lines)
            + "\n"
        )

    meta_block = ""
    if meta.get("preferred_detachments") or meta.get("core_combos"):
        meta_block = "\n11TH EDITION COMPETITIVE META BRIEFING:\n"
        if meta.get("preferred_detachments"):
            meta_block += "- Proven Detachments: " + "; ".join(meta["preferred_detachments"]) + "\n"
        if meta.get("core_combos"):
            meta_block += "- High-performing Meta Synergies:\n  * " + "\n  * ".join(meta["core_combos"]) + "\n"

    system_prompt = f"""You are an expert Warhammer 40,000 (11th Edition) competitive tournament list builder.
Build an optimized army list for '{faction_id}' to defeat '{opponent_faction}'.
Target Points Limit: {points_limit} pts (reach between {int(points_limit * 0.96)} and {points_limit} pts if available).
{meta_block}{enh_block}
STRICT RULES:
1. Use ONLY units from the candidate list below with exact `unit_id` values and valid model counts.
2. Specify the optimal weapon `loadout` for every unit. If a unit is marked `STATIC ONLY`, you MUST use one of its built weapons.
3. Use `enhancements` (up to 3, only on non-Epic-Hero CHARACTERs) to fill leftover points close to {points_limit} pts.
4. Exactly ONE CHARACTER unit must have `"is_warlord": true`.
5. Output ONLY valid JSON matching this schema:
{{
  "detachment": "Official 11th Edition Detachment Name",
  "strategy": "Concise 3-4 sentence tactical gameplan explaining how this list counters {opponent_faction}",
  "units": [
    {{
      "unit_id": "exact_id",
      "models": 6,
      "is_warlord": false,
      "loadout": "Recommended primary weapon loadout",
      "role": "e.g. Primary Damage Core / Anti-Tank / Scoring"
    }}
  ],
  "enhancements": [
    {{
      "name": "Exact Enhancement Name",
      "bearer_unit_id": "character_unit_id"
    }}
  ]
}}"""

    user_prompt = (
        f"Opponent: {opponent_faction}\n"
        f"Opponent Notes: {opponent_notes or 'Standard competitive tournament all-comers meta'}\n"
        f"Build a FULL {points_limit}-point competitive roster with recommended wargear and enhancements.\n\n"
        f"CANDIDATE UNITS:\n" + "\n".join(prompt_candidates)
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    url = f"{ollama_url.rstrip('/')}/api/chat"
    last_errors = []
    last_result = {}

    async with httpx.AsyncClient(timeout=180.0) as client:
        for attempt in range(1, 5):
            try:
                res = await client.post(
                    url,
                    json={
                        "model": model,
                        "messages": messages,
                        "format": "json",
                        "stream": False,
                        "options": {"temperature": 0.3, "num_ctx": 24576},
                    },
                )
                res.raise_for_status()
            except Exception as e:
                raise HTTPException(status_code=502, detail=f"Cannot reach Ollama at {url}: {e}")

            content = res.json().get("message", {}).get("content", "{}")
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError:
                messages.append({"role": "assistant", "content": content})
                messages.append({"role": "user", "content": "Invalid JSON. Respond strictly with raw JSON."})
                continue

            is_valid, errors, priced_result = validate_and_price_roster(
                parsed,
                unit_lookup,
                enh_lookup,
                inv_full_lookup,
                points_limit,
                inventory_mode,
                total_available_pool_points,
            )
            last_errors = errors
            last_result = priced_result

            if is_valid:
                priced_result["attempts"] = attempt
                priced_result["warnings"] = []
                return priced_result

            messages.append({"role": "assistant", "content": content})
            feedback = "Your roster has validation issues:\n- " + "\n- ".join(errors)
            feedback += "\nFix all issues (adjust unit counts, loadouts, or enhancements to reach ~2000 pts) and return the complete corrected JSON."
            messages.append({"role": "user", "content": feedback})

    last_result["attempts"] = 4
    last_result["warnings"] = last_errors
    return last_result
