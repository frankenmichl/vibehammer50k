import asyncio
import json
import os
import re
from datetime import date, datetime
from urllib.parse import urlencode

import httpx
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import backup
import import_log
import saved_lists
from config import (DB_PATH, DEFAULT_CLAUDE_MODEL, DEFAULT_OLLAMA_MODEL, DEFAULT_OLLAMA_URL, DEFAULT_OPENAI_URL,
                    LOCK_LLM_URLS, STATIC_DIR)
from database import (DatabaseMissingError, fetch_all_faction_ids, fetch_datasheets, fetch_detachments_for_faction,
                      fetch_units_for_faction)
import game_packs
from inventory import (add_custom_faction, army_game, delete_custom_faction, delete_game, delete_pack_unit,
                       get_model_contexts,
                       get_faction_model_counts, get_game, get_games, get_notebook, get_settings, load_inventory,
                       move_collection, save_game, save_notebook, save_pack_unit, save_settings, unit_builds,
                       update_unit_inventory)
from factions import (allows_unit, base_of, chapters_of, custom_factions, game_of, group_of, is_chapter_army,
                      is_custom, known_base, label, name_of, new_custom_id, rules_faction, unit_faction)
from list_builder import ArmyContext, explain_army_list, generate_army_list
from gw_export import gw_export
from list_import import _languages as gw_language_packs
from wargear import wargear_bounds, wargear_options
from llm import CLAUDE_SUGGESTED_MODELS, LLMError, list_models, ollama_model_details
import meta as meta_module
from meta import get_faction_meta, load_meta_guides, save_faction_meta
from list_import import describe_list, from_newrecruit, import_list

app = FastAPI(title="Vibehammer 50.000")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Cross-site request forgery: a web page you visit could make your browser send
# requests to the app on your network (a hidden form restoring a backup, say).
# Every request that changes something must carry this header; forms on other
# sites can't set it, and other sites' scripts would need CORS, which the app
# never grants. Unlike checking Origin, this works behind any reverse proxy.
CSRF_HEADER = "x-vibehammer"


@app.middleware("http")
async def require_app_header(request: Request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path.startswith("/api/") \
            and request.headers.get(CSRF_HEADER) != "1":
        return JSONResponse({"detail": "Requests that change data must come from the app."}, status_code=403)
    return await call_next(request)


@app.exception_handler(DatabaseMissingError)
async def database_missing_handler(request: Request, exc: DatabaseMissingError):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


class BuildGroup(BaseModel):
    count: int = Field(ge=0)
    magnetized: bool = False
    weapons: list[str] = []


class UpdateInventoryRequest(BaseModel):
    faction_id: str
    unit_id: str
    unit_name: str
    battle_ready: int = Field(ge=0)
    built: int = Field(ge=0)
    owned: int = Field(ge=0)
    builds: list[BuildGroup] = []
    notes: str = Field(default="", max_length=5000)
    core: bool = False
    banned: bool = False


class MetaUpdateRequest(BaseModel):
    preferred_detachments: list[str]
    core_combos: list[str]
    avoid_units: list[str]


class GenerateRequest(BaseModel):
    provider: Literal["ollama", "anthropic", "openai"] = "ollama"
    # Server URL for Ollama / OpenAI-compatible providers (unused for Claude).
    ollama_url: str = DEFAULT_OLLAMA_URL
    model: str = DEFAULT_OLLAMA_MODEL
    faction_id: str
    opponent_faction: str
    opponent_notes: str = Field(default="", max_length=20000)
    points_limit: int = Field(default=2000, ge=250, le=5000)
    inventory_mode: Literal["battle_ready", "built", "owned", "shopping"] = "built"
    think: bool = False
    # Optional: the player fixes the detachments / Force Disposition (else the model picks).
    detachments: list[str] = []
    force_disposition: str | None = None
    # The player's own rules for the army (hobby notebook) can be switched off.
    use_player_rules: bool = True


@app.get("/")
def serve_index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/factions")
def api_factions():
    """Factions with display names, most-collected first. Space Marine chapters
    and the player's own armies follow the faction they belong to; each has its
    own collection."""
    inv = load_inventory()
    counts = get_faction_model_counts(inv)

    def entry(f_id, parent=None):
        total = counts.get(f_id, 0)
        base = base_of(f_id)
        return {"id": f_id, "name": name_of(f_id), "parent": parent, "base": base,
                "base_name": name_of(base) if base else None, "custom": is_custom(f_id),
                "game": game_of(f_id), "total_models": total, "has_models": total > 0}

    own_by_group: dict[str, list[str]] = {}
    other_games: list[str] = []
    for f_id in sorted(custom_factions(), key=name_of):
        if game_of(f_id):
            other_games.append(f_id)
        else:
            own_by_group.setdefault(group_of(f_id), []).append(f_id)

    top = sorted((entry(f) for f in fetch_all_faction_ids()),
                 key=lambda x: (not x["has_models"], -x["total_models"], x["id"]))
    result = []
    for f in top:
        result.append(f)
        result.extend(entry(c, f["id"]) for c in chapters_of(f["id"]))
        result.extend(entry(c, f["id"]) for c in own_by_group.get(f["id"], []))
    # Armies of other games last, by game
    result.extend(entry(f) for f in sorted(other_games, key=lambda f: (game_of(f).lower(), name_of(f).lower())))
    return result


class NotebookRequest(BaseModel):
    scheme: str = Field(default="", max_length=20000)
    basing: str = Field(default="", max_length=20000)
    lore: str = Field(default="", max_length=20000)
    notes: str = Field(default="", max_length=20000)
    ai_rules: str = Field(default="", max_length=5000)


@app.get("/api/notebook/{faction_id}")
def api_get_notebook(faction_id: str):
    return get_notebook(faction_id)


@app.put("/api/notebook/{faction_id}")
def api_save_notebook(faction_id: str, req: NotebookRequest):
    """An army's hobby notebook (colour scheme, basing, lore, notes), per army."""
    return save_notebook(faction_id, req.model_dump(), date.today().isoformat())


class MoveCollectionRequest(BaseModel):
    source: str
    target: str
    notebook: bool = True


@app.get("/api/inventory/move-targets/{faction_id}")
def api_move_targets(faction_id: str):
    """Armies a collection can move to: the same models (Astartes, its chapters
    and own armies based on them; Necrons and own Necron armies...)."""
    group = unit_faction(faction_id)
    candidates = list(fetch_all_faction_ids()) + [c for f in fetch_all_faction_ids() for c in chapters_of(f)]
    candidates += list(custom_factions())
    return [{"id": f, "name": label(f)} for f in dict.fromkeys(candidates)
            if f != faction_id and unit_faction(f) == group]


@app.post("/api/inventory/move")
def api_move_collection(req: MoveCollectionRequest):
    if req.source == req.target or unit_faction(req.source) != unit_faction(req.target):
        raise HTTPException(status_code=400, detail="A collection can only move to an army with the same models.")
    allowed = {u["unit_id"] for u in fetch_units_for_faction(unit_faction(req.target))
               if allows_unit(req.target, u["restricted_to"])}
    return move_collection(req.source, req.target, allowed, req.notebook)


@app.get("/api/overview")
def api_overview():
    """All of the player's armies at a glance: collection progress, core units,
    saved lists and the colour scheme from the notebook. Most recently used first."""
    inv = load_inventory()
    lists = saved_lists.list_lists()
    armies = []
    ids = set(inv.get("factions", {})) | set(custom_factions()) | {l["faction_id"] for l in lists}
    for f_id in ids:
        entry = inv.get("factions", {}).get(f_id, {})
        units = entry.get("units", [])
        counts = {k: sum(u.get("models", {}).get(k, 0) for u in units) for k in ("battle_ready", "built", "owned")}
        total = sum(counts.values())
        mine = [l for l in lists if l["faction_id"] == f_id]
        book = entry.get("notebook") or {}
        if not (total or mine or any(str(book.get(k) or "").strip() for k in ("scheme", "basing", "lore", "notes"))
                or is_custom(f_id)):
            continue  # nothing entered for this army
        # First line of the colour scheme, without heading/list/quote markers
        # (but keeping **bold**, which the overview renders).
        scheme = next((t for t in (re.sub(r"^(#+|[-*>])\s+", "", line.strip())
                                   for line in str(book.get("scheme") or "").splitlines()) if t), "")
        last = max([d for d in (entry.get("updated"), book.get("updated"), mine[0]["created"] if mine else None) if d],
                   default="")
        armies.append({
            "id": f_id,
            "name": name_of(f_id),
            "base_name": name_of(base_of(f_id)) if base_of(f_id) else None,
            "game": game_of(f_id),
            "group": group_of(f_id),
            "models": total,
            **counts,
            "units": len([u for u in units if sum(u.get("models", {}).values())]),
            "core": sum(1 for u in units if u.get("core")),
            "banned": sum(1 for u in units if u.get("banned")),
            "lists": len(mine),
            "last_list": mine[0]["created"] if mine else None,
            "scheme": scheme,
            "last_used": last,
        })
    armies.sort(key=lambda a: (a["last_used"], a["models"]), reverse=True)
    totals = {k: sum(a[k] for a in armies) for k in ("models", "battle_ready", "built", "owned", "lists")}
    return {"armies": armies, "totals": {**totals, "armies": len(armies)}}


class CustomFactionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    base: str | None = None                                 # a 40k faction or chapter, or:
    game: str | None = Field(default=None, max_length=80)   # a game pack's id
    game_faction: str | None = Field(default=None, max_length=80)   # and a faction in it


@app.post("/api/custom-factions")
def api_add_custom_faction(req: CustomFactionRequest):
    """An own army based on any faction or chapter, e.g. a successor chapter,
    or an army of another game, whose units the player lists themselves."""
    name = req.name.strip()
    game = (req.game or "").strip()
    playable = set(fetch_all_faction_ids())
    if game:
        pack = get_game(game)
        if pack is None or game_packs.find_faction(pack, req.game_faction or "") is None:
            raise HTTPException(status_code=400, detail="Pick a game and one of its factions.")
    elif not req.base or not known_base(req.base) or unit_faction(req.base) not in playable:
        raise HTTPException(status_code=400, detail=f"Can't base an army on '{req.base}'.")
    if not name or any(name_of(f).lower() == name.lower() for f in [*custom_factions(), *playable]):
        raise HTTPException(status_code=400, detail=f"An army called '{name}' already exists.")
    f_id = new_custom_id(name)
    add_custom_faction(f_id, name, None if game else req.base, game or None, req.game_faction if game else None)
    return {"id": f_id, "name": name, "base": None if game else req.base, "game": game or None}


# --- Other games: settings, game packs, units of an army from a pack ------------------
class SettingsRequest(BaseModel):
    other_games: bool | None = None


@app.get("/api/settings")
def api_settings():
    return get_settings()


@app.put("/api/settings")
def api_save_settings(req: SettingsRequest):
    return save_settings({k: v for k, v in req.model_dump().items() if v is not None})


@app.get("/api/games")
def api_games():
    """The player's game packs, without their unit lists."""
    return sorted(({**p["game"], "factions": [{"id": f["id"], "name": f["name"], "units": len(f["units"])}
                                              for f in p["factions"]]}
                   for p in get_games().values()), key=lambda g: g["name"].lower())


@app.get("/api/games/{game_id}")
def api_game(game_id: str):
    pack = get_game(game_id)
    if pack is None:
        raise HTTPException(status_code=404, detail="No such game.")
    return pack


class NewGameRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)


@app.post("/api/games")
def api_new_game(req: NewGameRequest):
    pack = game_packs.new_pack(req.name)
    if pack["game"]["id"] in get_games():
        raise HTTPException(status_code=400, detail=f"There already is a game called '{req.name.strip()}'.")
    return save_game(pack)


@app.put("/api/games/{game_id}")
def api_save_game(game_id: str, pack: dict):
    """The whole pack from the editor; checked, and kept under its old id."""
    if get_game(game_id) is None:
        raise HTTPException(status_code=404, detail="No such game.")
    try:
        pack = game_packs.clean_pack({**pack, "game": {**(pack.get("game") or {}), "id": game_id}})
    except game_packs.PackError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return save_game(pack)


@app.delete("/api/games/{game_id}")
def api_delete_game(game_id: str):
    in_use = [name_of(f) for f, e in custom_factions().items() if e.get("game") == game_id]
    if in_use:
        raise HTTPException(status_code=400, detail="Still used by " + ", ".join(in_use) + ".")
    delete_game(game_id)
    return {"deleted": game_id}


@app.get("/api/games/{game_id}/export")
def api_export_game(game_id: str):
    pack = get_game(game_id)
    if pack is None:
        raise HTTPException(status_code=404, detail="No such game.")
    return Response(json.dumps(pack, indent=1, ensure_ascii=False), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{game_id}.vhpack.json"'})


MAX_PACK_BYTES = 5 * 1024 * 1024


@app.post("/api/games/import")
async def api_import_game(request: Request, replace: bool = False):
    """A pack someone shared; checked and reduced to the known fields."""
    body = await request.body()
    if len(body) > MAX_PACK_BYTES:
        raise HTTPException(status_code=413, detail="That file is far too big for a game pack.")
    try:
        pack = game_packs.clean_pack(json.loads(body))
    except ValueError as e:      # JSON errors and PackError
        raise HTTPException(status_code=400, detail=str(e) if isinstance(e, game_packs.PackError)
                            else "That file is not valid JSON.")
    if pack["game"]["id"] in get_games() and not replace:
        raise HTTPException(status_code=409, detail=f"You already have {pack['game']['name']}.")
    return save_game(pack)


class PackUnitRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    section: str = Field(default="", max_length=80)
    sizes: list[dict] | None = None


def _pack_error(e: Exception):
    raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/catalogue/{faction_id}")
def api_add_pack_unit(faction_id: str, req: PackUnitRequest):
    """A unit added from the inventory goes into the army's game pack."""
    try:
        return save_pack_unit(faction_id, req.name, req.section, sizes=req.sizes)
    except game_packs.PackError as e:
        _pack_error(e)


@app.put("/api/catalogue/{faction_id}/{unit_id}")
def api_change_pack_unit(faction_id: str, unit_id: str, req: PackUnitRequest):
    try:
        return save_pack_unit(faction_id, req.name, req.section, unit_id, sizes=req.sizes)
    except game_packs.PackError as e:
        _pack_error(e)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such unit.")


class GameListRequest(BaseModel):
    faction_id: str                       # the player's army of another game
    roster: dict                          # {"units": [{"unit_id", "models", "wargear": {id: n}, "is_warlord"}]}
    points_limit: int = Field(default=0, ge=0, le=100_000)
    organisation: str | None = None


@app.get("/api/game-lists/options/{faction_id}")
def api_game_list_options(faction_id: str):
    """What the list editor offers an army of another game: its pack faction's
    units (sizes, wargear, limits) and the pack's organisation charts."""
    pack, faction = army_game(faction_id)
    if pack is None or faction is None:
        raise HTTPException(status_code=400, detail="This army has no game pack.")
    return {"game": pack["game"], "army": name_of(faction_id), "sections": pack["sections"],
            "organisations": pack.get("organisations", []), "units": faction["units"]}


@app.post("/api/game-lists/check")
def api_check_game_list(req: GameListRequest):
    """Price and check a list of an army of another game (sizes, wargear,
    copies, organisation chart, points), and give it as text."""
    pack, faction = army_game(req.faction_id)
    if pack is None or faction is None:
        raise HTTPException(status_code=400, detail="This army has no game pack.")
    result = game_packs.check_list(pack, faction, req.roster, req.points_limit, req.organisation)
    result["text"] = game_packs.list_text(result, name_of(req.faction_id))
    return result


@app.delete("/api/catalogue/{faction_id}/{unit_id}")
def api_delete_pack_unit(faction_id: str, unit_id: str):
    delete_pack_unit(faction_id, unit_id)
    return {"deleted": unit_id}


@app.delete("/api/custom-factions/{faction_id}")
def api_delete_custom_faction(faction_id: str):
    if not is_custom(faction_id):
        raise HTTPException(status_code=404, detail="Only your own armies can be deleted.")
    delete_custom_faction(faction_id)
    saved_lists.delete_lists_of(faction_id)
    return {"status": "deleted"}


@app.get("/api/units/{faction_id}")
def api_units(faction_id: str):
    if game_of(faction_id):
        return _game_units(faction_id)
    # A chapter offers the Astartes units, without other chapters' units,
    # and keeps its own collection.
    db_units = [u for u in fetch_units_for_faction(unit_faction(faction_id))
                if not is_chapter_army(faction_id) or allows_unit(faction_id, u["restricted_to"])]
    inv = load_inventory()
    saved_units = inv.get("factions", {}).get(faction_id, {}).get("units", [])
    inv_map = {u["unit_id"]: u for u in saved_units}

    result = []
    for u in db_units:
        saved = inv_map.get(u["unit_id"], {})
        models = saved.get("models", {"battle_ready": 0, "built": 0, "owned": 0})
        opts = u["point_options"]
        pts_display = ", ".join(
            (str(o["models"]) if o["models_min"] == o["models"] else f"{o['models_min']}-{o['models']}")
            + f" models = {o['points']} pts"
            + (f" (copy #{o['unit_count_min']}+)" if o["unit_count_min"] > 1 else "")
            for o in opts
        ) or u["raw_points"]

        result.append({
            "unit_id": u["unit_id"],
            "name": u["name"],
            "keywords": u["keywords"],
            "points": pts_display,
            "weapon_names": u["weapon_names"],
            # Within its own chapter a chapter unit is an ordinary unit.
            "restricted_to": "" if is_chapter_army(faction_id) else u["restricted_to"],
            "battle_ready": models.get("battle_ready", 0),
            "built": models.get("built", 0),
            "owned": models.get("owned", 0),
            "builds": unit_builds(saved),
            "notes": saved.get("notes", ""),
            "core": bool(saved.get("core")),
            "banned": bool(saved.get("banned")),
        })
    return result


def _game_units(faction_id: str) -> list[dict]:
    """An army of another game: its faction's units from the game pack, with this
    army's counts."""
    _, faction = army_game(faction_id)
    saved = {u["unit_id"]: u for u in load_inventory().get("factions", {}).get(faction_id, {}).get("units", [])}
    result = []
    for u in (faction or {}).get("units", []):
        mine = saved.get(u["id"], {})
        models = mine.get("models", {})
        result.append({
            "unit_id": u["id"], "name": u["name"], "keywords": "", "section": u.get("section") or "",
            "points": game_packs.points_text(u), "sizes": u.get("sizes"), "weapon_names": [], "restricted_to": "",
            "own_unit": True, "battle_ready": models.get("battle_ready", 0), "built": models.get("built", 0),
            "owned": models.get("owned", 0), "builds": unit_builds(mine), "notes": mine.get("notes", ""),
            "core": bool(mine.get("core")), "banned": False,
        })
    return result


@app.post("/api/inventory/update")
def api_update_inventory(req: UpdateInventoryRequest):
    total = update_unit_inventory(
        req.faction_id,
        req.unit_id,
        req.unit_name,
        req.battle_ready,
        req.built,
        req.owned,
        [g.model_dump() for g in req.builds],
        req.notes,
        req.core,
        req.banned,
    )
    return {"status": "ok", "total_models": total}


@app.get("/api/meta/{faction_id}")
def api_get_meta(faction_id: str):
    """The briefing that applies, and whose it is: a chapter without one of its
    own gets the general Space Marine briefing, and the editor says so."""
    source = meta_module.meta_source(faction_id)
    return {**get_faction_meta(faction_id), "source_faction": source,
            "source_name": name_of(source) if source else None, "inherited": bool(source) and source != faction_id}


@app.post("/api/meta/{faction_id}")
def api_save_meta(faction_id: str, req: MetaUpdateRequest):
    """Saves the text lines into this army's own briefing, keeping the
    statistics (shares, win rates, staples) a meta pack brought."""
    save_faction_meta(faction_id, {**meta_module.own_briefing(faction_id), **req.model_dump()})
    return {"status": "ok"}


# --- Manual list editor ---------------------------------------------------------
class ValidateRequest(BaseModel):
    faction_id: str
    points_limit: int = Field(default=2000, ge=250, le=5000)
    inventory_mode: Literal["battle_ready", "built", "owned", "shopping"] = "shopping"
    force_disposition: str | None = None
    roster: dict


@app.post("/api/validate")
def api_validate(req: ValidateRequest):
    """Check a list the player edited by hand, exactly like a generated one
    (points, sizes, detachments, enhancements, leaders, warlord, collection)."""
    names = [str(n) for n in req.roster.get("detachments") or []]
    ctx = ArmyContext(req.faction_id, req.points_limit, req.inventory_mode, names or None,
                      req.force_disposition, all_units=True)
    ok, errors, warnings, result = ctx.validate(req.roster)
    # The model-facing wording mentions JSON fields; say it for people.
    errors = ["Pick at least one detachment above." if e.startswith("No detachment chosen") else e for e in errors]
    if not req.roster.get("units"):
        errors = [e for e in errors if e.startswith("Pick at least one detachment")]
        errors.append("The list is still empty: add units with ＋ Add unit.")  # the model-facing text says 'array'
    result.update(valid=ok, errors=errors, warnings=warnings, attempts=None, autofill=[], edited=True)
    return ctx.finish(result)


@app.get("/api/editor-options/{faction_id}")
def api_editor_options(faction_id: str):
    """What the editor offers per unit: legal squad sizes with their points,
    Warlord eligibility, which units it may lead; and the enhancements."""
    ctx = ArmyContext(faction_id, 2000, "shopping", all_units=True)
    units = {}
    for uid, u in ctx.unit_lookup.items():
        tiers = [o for o in u["point_options"] if o.get("unit_count_min", 1) <= 1]
        units[uid] = {
            "name": u["name"],
            "keywords": u["keywords"],
            "sizes": sorted({n for o in tiers for n in range(o["models_min"], o["models"] + 1)}),
            "tiers": [{"min": o["models_min"], "max": o["models"], "points": o["points"]} for o in tiers],
            "warlord_eligible": bool(u.get("warlord_eligible")),
            "leads": [b for b in ctx.leader_map.get(uid, []) if b in ctx.unit_lookup],
            "wargear": wargear_options(faction_id, uid),
        }
    return {
        "units": units,
        "enhancements": [{"name": e["name"], "points": e["points"], "detachment": e["detachment"],
                          "restrictions": e.get("restrictions", "")} for e in ctx.enhancements],
        "detachments": [{"name": d["name"], "dp": d["detachment_points"] or 0,
                         "dispositions": d["force_dispositions"]} for d in ctx.detachments],
    }


# --- Entering a list in the GW app ------------------------------------------------
class GwExportRequest(BaseModel):
    faction_id: str
    roster: dict
    language: str = "en"
    name: str = Field(default="", max_length=80)


@app.post("/api/export/gw")
def api_export_gw(req: GwExportRequest):
    """The list laid out like the GW app's own export (sections, order, labels),
    as a checklist for entering it by hand, and as text."""
    if not req.roster.get("units"):
        raise HTTPException(status_code=400, detail="There is no list to export.")
    return gw_export(req.faction_id, req.roster, req.language, req.name)


@app.get("/api/wargear/{faction_id}/{unit_id}")
def api_wargear(faction_id: str, unit_id: str, models: int = 1):
    """What a unit of this size can carry: per item the fewest and most a legal
    loadout has (min == max: fixed), for the editor's steppers."""
    return wargear_bounds(faction_id, unit_id, models)


@app.get("/api/export/gw/languages")
def api_export_gw_languages():
    return [{"code": "en", "name": "English"}] + [
        {"code": code, "name": pack.get("name", code)} for code, pack in gw_language_packs().items()]


# --- Saved lists ---------------------------------------------------------------
class ListUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    pinned: bool | None = None
    explanation: dict | None = None


class SaveListRequest(BaseModel):
    faction_id: str
    opponent_faction: str | None = None
    points_limit: int | None = None
    inventory_mode: str | None = None
    edited_from: str | None = None   # the saved list this edit started from
    name: str = Field(default="", max_length=80)
    result: dict


@app.post("/api/lists")
def api_save_list(req: SaveListRequest):
    """Keep a list made or edited by hand, as a new entry (the original stays)."""
    params = {**req.model_dump(exclude={"result", "name"}), "model": "manual"}
    list_id = saved_lists.save_list(params, req.result)
    if list_id is None:
        raise HTTPException(status_code=400, detail="An empty list can't be saved.")
    if req.name:
        saved_lists.update_list(list_id, {"name": req.name})
    return saved_lists._summary(saved_lists.get_list(list_id))


@app.get("/api/lists")
def api_lists(faction_id: str | None = None):
    return saved_lists.list_lists(faction_id)


@app.get("/api/lists/{list_id}")
def api_get_list(list_id: str):
    entry = saved_lists.get_list(list_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="That list no longer exists.")
    return entry


@app.patch("/api/lists/{list_id}")
def api_update_list(list_id: str, req: ListUpdate):
    """Name a list, keep it (★, never pruned), or store its explanation."""
    entry = saved_lists.update_list(list_id, req.model_dump(exclude_unset=True))
    if entry is None:
        raise HTTPException(status_code=404, detail="That list no longer exists.")
    return saved_lists._summary(entry)


@app.delete("/api/lists/{list_id}")
def api_delete_list(list_id: str):
    if not saved_lists.delete_list(list_id):
        raise HTTPException(status_code=404, detail="That list no longer exists.")
    return {"status": "deleted"}


# --- Backups -------------------------------------------------------------------
@app.get("/api/backup")
def api_backup():
    """Everything the player entered, as one file to keep somewhere safe."""
    data = backup.export_backup()
    return Response(json.dumps(data, indent=2, ensure_ascii=False), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="vibehammer-backup-{date.today()}.json"'})


MAX_BACKUP_BYTES = 50 * 1024 * 1024   # a real backup is well under 1 MB


@app.post("/api/restore")
async def api_restore(request: Request):
    body = await request.body()
    if len(body) > MAX_BACKUP_BYTES:
        raise HTTPException(status_code=413, detail="That file is far too big for a backup.")
    try:
        data = json.loads(body)
    except ValueError:
        raise HTTPException(status_code=400, detail="That file is not valid JSON.")
    try:
        return {"restored": backup.restore_backup(data)}
    except backup.BackupError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/backups")
def api_backups():
    current = {**backup.summarize(load_inventory()), "lists": len(saved_lists.list_lists())}
    return {"current": current, "snapshots": backup.list_snapshots(),
            "kept": backup.SNAPSHOTS_KEPT}


@app.get("/api/backups/{name}")
def api_backup_snapshot(name: str):
    try:
        path = backup.snapshot_path(name)
    except backup.BackupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return FileResponse(path, media_type="application/json", filename=name)


@app.post("/api/backups/{name}/restore")
def api_restore_snapshot(name: str):
    try:
        return {"restored": backup.restore_snapshot(name)}
    except backup.BackupError as e:
        raise HTTPException(status_code=404 if "Unknown" in str(e) else 400, detail=str(e))


# --- Rules data: version, freshness, updates ------------------------------------
def _in_container() -> bool:
    return os.path.exists("/.dockerenv") or os.path.exists("/run/.containerenv")


def _version_tuple(v: str) -> tuple:
    return tuple(int(p) if p.isdigit() else 0 for p in re.split(r"[.+-]", v or "0"))


@app.get("/api/meta-pack")
def api_export_meta_pack():
    """The whole meta briefing as a file, to keep or share."""
    pack = meta_module.export_meta_pack()
    name = f"vibehammer-meta-{pack['about'].get('updated') or date.today()}.vhmeta.json"
    return Response(json.dumps(pack, indent=1, ensure_ascii=False), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/api/meta-pack")
async def api_import_meta_pack(request: Request):
    """A newer briefing from a file: statistics only, checked field by field."""
    body = await request.body()
    if len(body) > MAX_PACK_BYTES:
        raise HTTPException(status_code=413, detail="That file is far too big for a meta pack.")
    try:
        pack = meta_module.clean_meta_pack(json.loads(body))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e) if isinstance(e, meta_module.MetaPackError)
                            else "That file is not valid JSON.")
    return meta_module.import_meta_pack(pack)


@app.get("/api/data-info")
def api_data_info():
    """How current the rules data and the meta briefing are."""
    import importlib.metadata

    from factions import dataset

    slates = sorted({(d.get("game_version") or {}).get("dataslate") or "" for d in dataset().detachments})
    dated = [s for s in slates if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s)]
    about = load_meta_guides().get("_about", {})
    built = DB_PATH.stat().st_mtime if DB_PATH.exists() else None
    return {
        "app": {"version": import_log.app_version()},
        "rules": {
            "package": "wh40kdc",
            "version": importlib.metadata.version("wh40kdc"),
            "dataslate": dated[-1] if dated else None,
            "provisional": any(not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) for s in slates if s),
            "database_built": datetime.fromtimestamp(built).isoformat(timespec="minutes") if built else None,
        },
        "meta": {"window": about.get("window"), "source": about.get("source"), "updated": about.get("updated"),
                 # Collected before the latest balance update: units' value may have changed since
                 "stale": bool(about.get("updated") and dated and about["updated"] < dated[-1])},
        "install": "container" if _in_container() else "source",
    }


@app.get("/api/data-info/latest")
async def api_data_latest():
    """Ask PyPI for the newest rules data package (no user data is sent)."""
    import importlib.metadata

    current = importlib.metadata.version("wh40kdc")
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            res = await client.get("https://pypi.org/pypi/wh40kdc/json")
            res.raise_for_status()
            latest = res.json()["info"]["version"]
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not reach PyPI: {type(e).__name__}")
    return {"current": current, "latest": latest, "update_available": _version_tuple(latest) > _version_tuple(current)}


def llm_url(provider: str, url: str) -> str:
    """The LLM server to talk to. With VIBEHAMMER_LOCK_LLM_URLS the browser's
    choice is ignored, so nobody can make the server fetch arbitrary URLs."""
    if LOCK_LLM_URLS or not url:
        return DEFAULT_OPENAI_URL if provider == "openai" else DEFAULT_OLLAMA_URL
    return url


@app.get("/api/config")
def api_config():
    """Defaults for the UI, set by the server's environment."""
    return {
        "ollama_url": DEFAULT_OLLAMA_URL,
        "ollama_model": DEFAULT_OLLAMA_MODEL,
        "openai_url": DEFAULT_OPENAI_URL,
        "claude_model": DEFAULT_CLAUDE_MODEL,
        "llm_urls_locked": LOCK_LLM_URLS,
    }


@app.get("/api/llm/models")
async def api_llm_models(provider: str = "ollama", url: str = DEFAULT_OLLAMA_URL, details: bool = False):
    """The models the chosen AI offers. details=1 (Ollama): with parameters and
    size, to help choose; otherwise just the names."""
    try:
        if details and provider == "ollama":
            measured = get_model_contexts()
            return [{**m, "context": measured.get(m["name"])} for m in await ollama_model_details(llm_url(provider, url))]
        return await list_models(provider, llm_url(provider, url))
    except LLMError as e:
        fallback = CLAUDE_SUGGESTED_MODELS if provider == "anthropic" else []
        return {"error": str(e), "models": fallback}


@app.get("/api/ollama/models")
async def api_ollama_models(ollama_url: str = DEFAULT_OLLAMA_URL):
    return await api_llm_models("ollama", ollama_url)


def keep_list(req: "GenerateRequest", result: dict) -> dict:
    """Save a generated list so it isn't lost; the result carries its id."""
    params = req.model_dump(exclude={"ollama_url"})  # where the AI runs is not worth keeping
    result["saved_id"] = saved_lists.save_list(params, result)
    return result


@app.post("/api/generate")
async def api_generate(req: GenerateRequest):
    return keep_list(req, await generate_army_list(
        provider=req.provider,
        llm_url=llm_url(req.provider, req.ollama_url),
        model=req.model,
        faction_id=req.faction_id,
        opponent_faction=req.opponent_faction,
        opponent_notes=req.opponent_notes,
        points_limit=req.points_limit,
        inventory_mode=req.inventory_mode,
        detachment_choice=req.detachments,
        disposition_choice=req.force_disposition,
        use_player_rules=req.use_player_rules,
        think=req.think,
    ))


@app.post("/api/generate/stream")
async def api_generate_stream(req: GenerateRequest):
    """Like /api/generate, but streams progress as NDJSON lines while the model
    works ({"step": "writing", "chars": ...}), ending with {"step": "result",
    "result": ...} or {"step": "error", "status": ..., "detail": ...}."""
    queue: asyncio.Queue = asyncio.Queue()

    async def run():
        try:
            result = await generate_army_list(
                provider=req.provider, llm_url=llm_url(req.provider, req.ollama_url), model=req.model,
                faction_id=req.faction_id, opponent_faction=req.opponent_faction,
                opponent_notes=req.opponent_notes, points_limit=req.points_limit,
                inventory_mode=req.inventory_mode, think=req.think, progress=queue.put_nowait,
                detachment_choice=req.detachments, disposition_choice=req.force_disposition,
                use_player_rules=req.use_player_rules,
            )
            queue.put_nowait({"step": "result", "result": keep_list(req, result)})
        except HTTPException as e:
            queue.put_nowait({"step": "error", "status": e.status_code, "detail": e.detail})
        except DatabaseMissingError as e:
            queue.put_nowait({"step": "error", "status": 503, "detail": str(e)})
        except Exception as e:  # report instead of silently ending the stream
            queue.put_nowait({"step": "error", "status": 500, "detail": f"{type(e).__name__}: {e}"})
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(run())

    async def lines():
        try:
            while (item := await queue.get()) is not None:
                yield json.dumps(item) + "\n"
        finally:
            task.cancel()  # the browser went away: stop keeping the model busy

    return StreamingResponse(lines(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/detachments/{faction_id}")
def api_detachments(faction_id: str):
    """Everything the army-setup picker needs: battle sizes, the faction's
    detachments with DP and Force Dispositions, and the meta's proven line-ups."""
    detachments = fetch_detachments_for_faction(rules_faction(faction_id))
    by_name = {d["name"]: d for d in detachments}
    presets = []
    for rank, line in enumerate(get_faction_meta(faction_id).get("preferred_detachments", []), start=1):
        names = [n.strip() for n in line.split(" (")[0].split(" + ")]
        if names and all(n in by_name for n in names):
            presets.append({"rank": rank, "detachments": names,
                            "dp": sum(by_name[n]["detachment_points"] or 0 for n in names)})
    return {
        "battle_sizes": [
            {"id": "incursion", "name": "Incursion", "points": 1000, "dp": 2, "enhancements": 2},
            {"id": "strike-force", "name": "Strike Force", "points": 2000, "dp": 3, "enhancements": 4},
        ],
        "detachments": [
            {"name": d["name"], "dp": d["detachment_points"], "dispositions": d["force_dispositions"]}
            for d in detachments
        ],
        "presets": presets,
    }


@app.get("/api/datasheets/{faction_id}")
def api_datasheets(faction_id: str, units: str = ""):
    """Compact datasheets for a comma-separated list of unit ids (one request per list)."""
    ids = [u.strip() for u in units.split(",") if u.strip()][:60]
    sheets = fetch_datasheets(unit_faction(faction_id), ids)
    for uid, sheet in sheets.items():
        sheet["options"] = wargear_options(faction_id, uid)
    return sheets


class ExplainRequest(BaseModel):
    provider: Literal["ollama", "anthropic", "openai"] = "ollama"
    ollama_url: str = DEFAULT_OLLAMA_URL
    model: str = DEFAULT_OLLAMA_MODEL
    think: bool = False
    faction_id: str
    opponent_faction: str
    roster: dict


@app.post("/api/explain")
async def api_explain(req: ExplainRequest):
    return await explain_army_list(
        req.provider, llm_url(req.provider, req.ollama_url), req.model, req.faction_id, req.opponent_faction,
        req.roster, req.think,
    )


class ImportRequest(BaseModel):
    text: str = Field(max_length=200_000)   # a 3000-point export is ~10k characters


@app.post("/api/import/list")
def api_import_list(req: ImportRequest):
    """An opponent's list as pasted text or file content, in any format wh40kdc
    knows. Unknown text is no error: the UI passes it to the model as notes."""
    parsed = import_list(req.text)
    if parsed["recognized"]:
        parsed["summary"] = describe_list(parsed)
    # Unknown terms go into the import-problem log, for reporting.
    parsed["logged"] = import_log.record(req.text, parsed) is not None
    return parsed


@app.get("/api/import-problems")
def api_import_problems():
    entries = import_log.read_all()
    title, body = import_log.issue_text(entries) if entries else ("", "")
    issue = (f"{import_log.ISSUES_URL}?{urlencode({'title': title, 'body': body, 'labels': 'import'})}"
             if entries else None)
    return {"entries": [{k: v for k, v in e.items() if k != "text"} for e in entries][::-1],
            "count": len(entries), "issue_url": issue}


@app.get("/api/import-problems/download")
def api_import_problems_download():
    path = import_log.log_path()
    if not path.exists():
        raise HTTPException(status_code=404, detail="No import problems logged.")
    return FileResponse(path, media_type="application/x-ndjson",
                        filename=f"vibehammer-import-problems-{date.today()}.jsonl")


@app.delete("/api/import-problems")
def api_import_problems_clear():
    import_log.clear()
    return {"status": "cleared"}


@app.post("/api/import/newrecruit")
def api_import_newrecruit(req: ImportRequest):
    try:
        parsed = from_newrecruit(req.text)
    except Exception as e:  # unreadable or foreign files: tell the user, don't 500
        raise HTTPException(status_code=400, detail=f"Could not read the list: {e}")
    return {**parsed, "summary": describe_list(parsed)}


if __name__ == "__main__":
    import os
    import uvicorn
    uvicorn.run(
        "app:app",
        host=os.environ.get("BIND", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8000")),
        reload=True,
    )
