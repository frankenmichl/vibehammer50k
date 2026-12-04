// 🎲 Other games: settings, game packs, their lists and unit lists; moving collections.
// Part of the app's script, split into files that load in order (see index.html);
// top-level code may only use what an earlier file (or this one) defines.

// --- Settings and game packs (other games) ---------------------------------------------
let appSettings = { other_games: false };

async function loadAppSettings() {   // the server's settings (other games...)
  try {
    appSettings = await (await fetch("/api/settings")).json();
  } catch {
    // keep the defaults
  }
  applySettings();
}

function applySettings() {
  document.getElementById("games-tab-btn").hidden = !appSettings.other_games;
  document.getElementById("setting-other-games").checked = !!appSettings.other_games;
}

document.getElementById("setting-other-games").addEventListener("change", async e => {
  const res = await fetch("/api/settings", {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ other_games: e.target.checked }),
  });
  if (res.ok) appSettings = await res.json();
  applySettings();
  await populateFactionDropdowns(true);
  updateListsButtons();
});

async function fillNewArmyGames() {
  const games = await (await fetch("/api/games")).json();
  const select = document.getElementById("new-army-game");
  select.innerHTML = games.map(g => `<option value="${esc(g.id)}">${esc(g.name)}</option>`).join("");
  const fill = () => {
    const game = games.find(g => g.id === select.value);
    document.getElementById("new-army-game-faction").innerHTML = (game ? game.factions : [])
      .map(f => `<option value="${esc(f.id)}">${esc(f.name)}</option>`).join("");
  };
  select.onchange = fill;
  fill();
  document.getElementById("new-army-game-hint").hidden = games.some(g => g.factions.length);
}

// The 🎲 Games tab: the player's packs, and an editor for one of them.
let editingPack = null;     // the whole pack while it is being edited
let editingFaction = null;  // id of the faction whose units are shown
let editingOrg = null;      // id of the organisation chart shown
const expandedUnits = new Set();   // unit rows showing their wargear

async function loadGames() {
  const games = await (await fetch("/api/games")).json();
  document.getElementById("games-list").innerHTML = games.length ? `<div class="snapshot-list">${games.map(g => `
    <div class="snapshot"><div>
      <strong>${esc(g.name)}</strong>${g.edition ? ` <small>${esc(g.edition)}</small>` : ""}
      <small>${g.factions.length} faction${g.factions.length === 1 ? "" : "s"} ·
        ${g.factions.reduce((n, f) => n + f.units, 0)} units${g.author ? ` · by ${esc(g.author)}` : ""}</small>
    </div>
    <div class="snapshot-actions">
      <button class="copy-btn" data-open-game="${esc(g.id)}">✏️ Edit</button>
      <a class="copy-btn" href="/api/games/${encodeURIComponent(g.id)}/export" download>⬇ Export</a>
    </div></div>`).join("")}</div>`
    : `<p class="data-note">No games yet: start one, or import a pack someone shared.</p>`;
}

document.getElementById("games-list").addEventListener("click", e => {
  const btn = e.target.closest("[data-open-game]");
  if (btn) openGameEditor(btn.dataset.openGame);
});

document.getElementById("new-game-btn").addEventListener("click", async () => {
  const name = prompt("Name of the game (e.g. Horus Heresy):");
  if (!name || !name.trim()) return;
  const res = await fetch("/api/games", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }),
  });
  const data = await readJson(res);
  if (!res.ok) { document.getElementById("games-status").textContent = "⚠ " + (data.detail || res.statusText); return; }
  await loadGames();
  openGameEditor(data.game.id);
});

document.getElementById("import-game-file").addEventListener("change", async e => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  const status = document.getElementById("games-status");
  const text = await file.text();
  let res = await fetch("/api/games/import", { method: "POST", body: text });
  let data = await readJson(res);
  if (res.status === 409 && confirm(`${data.detail} Replace it with the pack from the file?`)) {
    res = await fetch("/api/games/import?replace=true", { method: "POST", body: text });
    data = await readJson(res);
  }
  status.textContent = res.ok ? `✓ Imported ${data.game.name}.` : (res.status === 409 ? "" : "⚠ " + (data.detail || res.statusText));
  loadGames();
});

async function openGameEditor(gameId) {
  editingPack = await (await fetch("/api/games/" + encodeURIComponent(gameId))).json();
  editingFaction = (editingPack.factions[0] || {}).id || null;
  editingOrg = ((editingPack.organisations || [])[0] || {}).id || null;
  expandedUnits.clear();
  renderGameEditor();
  document.getElementById("game-editor").scrollIntoView({ behavior: "smooth" });
}

function renderGameEditor() {
  const box = document.getElementById("game-editor");
  const p = editingPack;
  if (!p) { box.hidden = true; return; }
  box.hidden = false;
  const faction = p.factions.find(f => f.id === editingFaction);
  const sections = `<datalist id="pack-sections">${p.sections.map(s => `<option value="${esc(s)}"></option>`).join("")}</datalist>`;
  box.innerHTML = `
    <div class="roster-header">
      <h2 style="margin:0">✏️ ${esc(p.game.name)}</h2>
      <div class="edit-actions">
        <button class="primary-btn" id="pack-save">💾 Save</button>
        <button class="copy-btn" id="pack-close">Close</button>
      </div>
    </div>
    <div id="pack-status" class="data-status"></div>
    <div class="pack-fields">
      <label class="edit-field">Game<input type="text" data-pack="name" value="${esc(p.game.name)}" maxlength="80"></label>
      <label class="edit-field">Edition<input type="text" data-pack="edition" value="${esc(p.game.edition)}" maxlength="80" placeholder="e.g. 3rd"></label>
      <label class="edit-field">Made by<input type="text" data-pack="author" value="${esc(p.game.author)}" maxlength="80" placeholder="your name, if you share it"></label>
    </div>
    <h3 class="roster-section">Factions</h3>
    <div class="chip-row">
      ${p.factions.map(f => `<button class="chip${f.id === editingFaction ? " active" : ""}" data-pack-faction="${esc(f.id)}">${esc(f.name)} <small>${f.units.length}</small></button>`).join("")}
      <button class="copy-btn" id="pack-add-faction">+ Faction</button>
    </div>
    ${faction ? `
      <div class="pack-fields">
        <label class="edit-field">Faction name<input type="text" id="pack-faction-name" value="${esc(faction.name)}" maxlength="80"></label>
        <button class="copy-btn danger" id="pack-delete-faction">Remove faction</button>
      </div>
      <h3 class="roster-section">Units of ${esc(faction.name)}</h3>
      ${sections}
      <div class="pack-units">
        ${faction.units.map((u, i) => packUnitRow(u, i)).join("")}
      </div>
      <button class="copy-btn add-unit-btn" id="pack-add-unit">+ Unit</button>` : ""}
    ${orgEditorHtml(p)}
    <p class="data-note">Names, sections, squad sizes, wargear and points only: please don't add rules texts to a
      pack you share. Section order is the order units appear in.</p>
    <div class="data-buttons">
      <a class="copy-btn" href="/api/games/${encodeURIComponent(p.game.id)}/export" download>⬇ Export pack</a>
      <button class="copy-btn danger" id="pack-delete">Delete game</button>
    </div>`;
}

function orgEditorHtml(p) {
  p.organisations = p.organisations || [];
  const org = p.organisations.find(o => o.id === editingOrg);
  const sections = p.sections.map(s => `<option value="${esc(s)}"></option>`).join("");
  return `
    <h3 class="roster-section">Organisation charts</h3>
    <p class="data-note">Optional: how many units of each section a list may have (e.g. HQ 1–2, Troops 2–6).
      Lists are checked against the chart they pick.</p>
    <div class="chip-row">
      ${p.organisations.map(o => `<button class="chip${o.id === editingOrg ? " active" : ""}" data-pack-org="${esc(o.id)}">${esc(o.name)}</button>`).join("")}
      <button class="copy-btn" id="pack-add-org">+ Chart</button>
    </div>
    ${org ? `
      <div class="pack-fields">
        <label class="edit-field">Chart name<input type="text" data-org="name" value="${esc(org.name)}" maxlength="80"></label>
        <button class="copy-btn danger" id="pack-delete-org">Remove chart</button>
      </div>
      <datalist id="pack-org-sections">${sections}</datalist>
      ${org.slots.map((s, i) => `
        <div class="pack-slot" data-slot-index="${i}">
          <input type="text" data-s="section" value="${esc(s.section)}" list="pack-org-sections" maxlength="80" placeholder="Section" aria-label="Section">
          <label class="pack-num">Fewest<input type="number" data-s="min" value="${s.min}" min="0"></label>
          <label class="pack-num">Most<input type="number" data-s="max" value="${s.max}" min="0"></label>
          <button class="copy-btn" data-slot-remove aria-label="Remove slot">✕</button>
        </div>`).join("")}
      <button class="copy-btn" id="pack-add-slot">+ Slot</button>` : ""}`;
}

function packUnitRow(u, i) {
  const s = (u.sizes && u.sizes[0]) || { min: 1, max: 1, points: 0, per_model: 0 };
  u.wargear = u.wargear || [];
  const open = expandedUnits.has(i);
  const extra = `
    <button class="copy-btn pack-more" data-u-expand aria-expanded="${open}">⚙️ Wargear & limits${u.wargear.length ? ` (${u.wargear.length})` : ""}</button>
    ${open ? `<div class="pack-wargear">
      <label class="pack-num">Most per list (0: any)<input type="number" data-u="max_per_list" value="${u.max_per_list || 0}" min="0"></label>
      ${u.wargear.map((w, wi) => `
        <div class="pack-wg" data-wg-index="${wi}">
          <input type="text" data-w="name" value="${esc(w.name)}" maxlength="80" placeholder="Wargear option" aria-label="Wargear name">
          <label class="pack-num">Points each<input type="number" data-w="points" value="${w.points || 0}" min="0"></label>
          <label class="pack-num">At most<input type="number" data-w="max" value="${w.max || 0}" min="0"></label>
          <label class="pack-num">per … models<input type="number" data-w="per_models" value="${w.per_models || 0}" min="0"></label>
          <button class="copy-btn" data-w-remove aria-label="Remove ${esc(w.name)}">✕</button>
        </div>`).join("")}
      <button class="copy-btn" data-w-add>+ Wargear</button>
      <p class="data-note">"At most 1 per 5 models": 1 and 5. "At most 2": 2 and 0. 0 and 0: one per model.</p>
    </div>` : ""}`;
  return `
    <div class="pack-unit" data-unit-index="${i}">
      <input type="text" data-u="name" value="${esc(u.name)}" maxlength="80" placeholder="Unit name" aria-label="Unit name">
      <input type="text" data-u="section" value="${esc(u.section)}" maxlength="80" list="pack-sections" placeholder="Section" aria-label="Section">
      <label class="pack-num">Models<input type="number" data-u="min" value="${s.min}" min="1" aria-label="Fewest models"></label>
      <label class="pack-num">to<input type="number" data-u="max" value="${s.max}" min="1" aria-label="Most models"></label>
      <label class="pack-num">Points<input type="number" data-u="points" value="${s.points}" min="0" aria-label="Points"></label>
      <label class="pack-num">+/model<input type="number" data-u="per_model" value="${s.per_model}" min="0" aria-label="Points per extra model"></label>
      <label class="pack-check"><input type="checkbox" data-u="character" ${u.character ? "checked" : ""}> Character</label>
      <button class="copy-btn" data-u-remove title="Remove this unit" aria-label="Remove ${esc(u.name)}">✕</button>
      ${extra}
    </div>`;
}

// Edits go into editingPack as they are typed; 💾 Save sends the whole pack.
document.getElementById("game-editor").addEventListener("input", e => {
  const p = editingPack;
  if (!p) return;
  const field = e.target.dataset.pack;
  if (field) { p.game[field] = e.target.value; return; }
  const org = (p.organisations || []).find(o => o.id === editingOrg);
  if (e.target.dataset.org === "name" && org) { org.name = e.target.value; return; }
  const slotRow = e.target.closest("[data-slot-index]");
  if (slotRow && org) {
    const slot = org.slots[Number(slotRow.dataset.slotIndex)];
    const key = e.target.dataset.s;
    slot[key] = key === "section" ? e.target.value : Math.max(0, Number(e.target.value) || 0);
    return;
  }
  const faction = p.factions.find(f => f.id === editingFaction);
  if (e.target.id === "pack-faction-name" && faction) { faction.name = e.target.value; return; }
  const row = e.target.closest("[data-unit-index]");
  if (!row || !faction) return;
  const u = faction.units[Number(row.dataset.unitIndex)];
  const wgRow = e.target.closest("[data-wg-index]");
  if (wgRow) {
    const w = u.wargear[Number(wgRow.dataset.wgIndex)];
    const wkey = e.target.dataset.w;
    w[wkey] = wkey === "name" ? e.target.value : Math.max(0, Number(e.target.value) || 0);
    return;
  }
  const key = e.target.dataset.u;
  if (key === "max_per_list") { u.max_per_list = Math.max(0, Number(e.target.value) || 0); return; }
  u.sizes = u.sizes && u.sizes.length ? u.sizes : [{ min: 1, max: 1, points: 0, per_model: 0 }];
  if (key === "name" || key === "section") u[key] = e.target.value;
  else if (key === "character") u.character = e.target.checked;
  else if (key) u.sizes[0][key] = Number(e.target.value) || 0;
});

document.getElementById("game-editor").addEventListener("change", e => {
  if (e.target.dataset.u === "character") e.target.dispatchEvent(new Event("input", { bubbles: true }));
});

document.getElementById("game-editor").addEventListener("click", async e => {
  const p = editingPack;
  if (!p) return;
  const faction = p.factions.find(f => f.id === editingFaction);
  const chip = e.target.closest("[data-pack-faction]");
  if (chip) { editingFaction = chip.dataset.packFaction; expandedUnits.clear(); renderGameEditor(); return; }
  const orgChip = e.target.closest("[data-pack-org]");
  if (orgChip) { editingOrg = orgChip.dataset.packOrg; renderGameEditor(); return; }
  p.organisations = p.organisations || [];
  const org = p.organisations.find(o => o.id === editingOrg);
  if (e.target.id === "pack-add-org") {
    const name = prompt("Name of the organisation chart (e.g. Crusade Force Organisation):");
    if (!name || !name.trim()) return;
    const id = "new-" + Date.now();
    p.organisations.push({ id, name: name.trim(), slots: p.sections.map(s => ({ section: s, min: 0, max: 0 })) });
    editingOrg = id;
    renderGameEditor();
    return;
  }
  if (e.target.id === "pack-delete-org" && org) {
    p.organisations = p.organisations.filter(o => o !== org);
    editingOrg = (p.organisations[0] || {}).id || null;
    renderGameEditor();
    return;
  }
  if (e.target.id === "pack-add-slot" && org) { org.slots.push({ section: "", min: 0, max: 1 }); renderGameEditor(); return; }
  if (e.target.closest("[data-slot-remove]") && org) {
    org.slots.splice(Number(e.target.closest("[data-slot-index]").dataset.slotIndex), 1);
    renderGameEditor();
    return;
  }
  const unitRow = e.target.closest("[data-unit-index]");
  const rowIndex = unitRow ? Number(unitRow.dataset.unitIndex) : -1;
  if (e.target.closest("[data-u-expand]") && faction) {
    if (expandedUnits.has(rowIndex)) expandedUnits.delete(rowIndex); else expandedUnits.add(rowIndex);
    renderGameEditor();
    return;
  }
  if (e.target.closest("[data-w-add]") && faction) {
    const u = faction.units[rowIndex];
    u.wargear = u.wargear || [];
    u.wargear.push({ name: "", points: 0, max: 1, per_models: 0 });
    renderGameEditor();
    return;
  }
  if (e.target.closest("[data-w-remove]") && faction) {
    faction.units[rowIndex].wargear.splice(Number(e.target.closest("[data-wg-index]").dataset.wgIndex), 1);
    renderGameEditor();
    return;
  }
  if (e.target.id === "pack-add-faction") {
    const name = prompt("Name of the faction (e.g. Legiones Astartes):");
    if (!name || !name.trim()) return;
    const id = "new-" + Date.now();       // the server gives it a proper id on save
    p.factions.push({ id, name: name.trim(), units: [] });
    editingFaction = id;
    renderGameEditor();
    return;
  }
  if (e.target.id === "pack-delete-faction" && faction) {
    if (!confirm(`Remove ${faction.name} and its ${faction.units.length} units from the pack?`)) return;
    p.factions = p.factions.filter(f => f !== faction);
    editingFaction = (p.factions[0] || {}).id || null;
    renderGameEditor();
    return;
  }
  if (e.target.id === "pack-add-unit" && faction) {
    faction.units.push({ name: "", section: "", character: false, sizes: [{ min: 1, max: 1, points: 0, per_model: 0 }] });
    renderGameEditor();
    const rows = document.querySelectorAll(".pack-unit");
    if (rows.length) rows[rows.length - 1].querySelector("input").focus();
    return;
  }
  if (e.target.closest("[data-u-remove]") && faction) {
    faction.units.splice(rowIndex, 1);
    expandedUnits.clear();
    renderGameEditor();
    return;
  }
  if (e.target.id === "pack-close") { editingPack = null; renderGameEditor(); return; }
  if (e.target.id === "pack-delete") {
    if (!confirm(`Delete ${p.game.name}? Export it first if you might want it back.`)) return;
    const res = await fetch("/api/games/" + encodeURIComponent(p.game.id), { method: "DELETE" });
    const data = await readJson(res);
    if (!res.ok) { document.getElementById("pack-status").textContent = "⚠ " + (data.detail || res.statusText); return; }
    editingPack = null;
    renderGameEditor();
    loadGames();
    return;
  }
  if (e.target.id === "pack-save") {
    // New factions and charts get their id from their name on the server; empty rows are dropped.
    const withoutTempId = x => { const { id, ...rest } = x; return id && id.startsWith("new-") ? rest : x; };
    const pack = { ...p,
      factions: p.factions.map(f => ({ ...withoutTempId(f), units: f.units.filter(u => u.name.trim()).map(u => ({
        ...u, wargear: (u.wargear || []).filter(w => (w.name || "").trim()) })) })),
      organisations: (p.organisations || []).map(o => ({ ...withoutTempId(o),
        slots: o.slots.filter(s => (s.section || "").trim()) })) };
    const orgIndex = (p.organisations || []).findIndex(o => o.id === editingOrg);
    const factionIndex = p.factions.indexOf(faction);
    const res = await fetch("/api/games/" + encodeURIComponent(p.game.id), {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(pack),
    });
    const data = await readJson(res);
    const status = document.getElementById("pack-status");
    if (!res.ok) { status.textContent = "⚠ " + (data.detail || res.statusText); return; }
    editingPack = data;
    editingFaction = ((data.factions[factionIndex] || data.factions[0]) || {}).id || null;
    editingOrg = ((data.organisations[orgIndex] || data.organisations[0]) || {}).id || null;
    renderGameEditor();
    document.getElementById("pack-status").textContent = "✓ Saved.";
    loadGames();
    populateFactionDropdowns(true);
  }
});

// --- Lists for armies of other games (from their game pack) ----------------------------
// A list editor of its own: units from the pack faction, squad sizes, wargear,
// Warlord; the server prices and checks it (sizes, wargear limits, copies,
// organisation chart, points) after every change.
let gameEdit = null;     // {factionId, options, roster: {units}, pointsLimit, organisation, result, editedFrom}
let gameCheckSeq = 0;

async function startGameList(factionId, from = null) {
  const out = listOut;
  const res = await fetch("/api/game-lists/options/" + encodeURIComponent(factionId));
  const options = await readJson(res);
  if (!res.ok) { out.innerHTML = `<div class="warn-box">${esc(options.detail || res.statusText)}</div>`; return; }
  const result = from && from.result;
  gameEdit = {
    factionId, options, editedFrom: from ? from.id : null,
    pointsLimit: (result && result.points_limit) || 2000,
    organisation: (result && result.organisation) || ((options.organisations[0] || {}).id || null),
    roster: { units: (result ? result.units : []).map(u => ({
      unit_id: u.unit_id, models: u.models, is_warlord: !!u.is_warlord,
      wargear: Object.fromEntries((u.wargear || []).map(w => [w.id, w.count])),
    })) },
    result: null,
  };
  renderGameListEditor(out);
  checkGameList();
}

function gameUnitOptions(unitId) {
  return gameEdit.options.units.find(u => u.id === unitId);
}

function gameSizes(unit) {
  const sizes = new Set();
  (unit.sizes || []).forEach(s => { for (let n = s.min; n <= s.max; n++) sizes.add(n); });
  return [...sizes].sort((a, b) => a - b);
}

function gameWargearLimit(item, models) {
  if (item.per_models) return Math.floor(models / item.per_models) * Math.max(1, item.max || 1);
  return item.max || models;
}

function renderGameListEditor(out = listOut) {
  const g = gameEdit;
  const bySection = {};
  g.options.units.forEach(u => { (bySection[u.section || "Units"] = bySection[u.section || "Units"] || []).push(u); });
  out.innerHTML = `
    <div class="roster-header">
      <div>
        <h2 style="margin:0; font-size:1.2rem;">✏️ ${esc(g.options.army)} <small>(${esc(g.options.game.name)})</small></h2>
        <div id="game-status" class="edit-status">Checking…</div>
      </div>
      <div class="edit-actions">
        <button class="primary-btn" id="game-list-save">💾 Save list</button>
        <button class="copy-btn" id="game-list-cancel">Cancel</button>
      </div>
    </div>
    <div class="edit-setup">
      <label class="edit-field">Points<input type="number" id="game-points" value="${esc(g.pointsLimit)}" min="0" step="250"></label>
      <label class="edit-field">Organisation chart
        <select id="game-org">
          <option value="">— none —</option>
          ${g.options.organisations.map(o => `<option value="${esc(o.id)}" ${o.id === g.organisation ? "selected" : ""}>${esc(o.name)}</option>`).join("")}
        </select></label>
    </div>
    <div id="game-slots" class="game-slots"></div>
    <div id="game-problems"></div>
    <div class="edit-cards">${g.roster.units.map((u, i) => gameCardHtml(u, i)).join("")}</div>
    <div class="game-add">
      <select id="game-add-unit" aria-label="Unit to add">
        ${Object.entries(bySection).map(([sec, units]) => `<optgroup label="${esc(sec)}">${units
          .sort((a, b) => byAppName(a.name, b.name))
          .map(u => `<option value="${esc(u.id)}">${esc(u.name)}</option>`).join("")}</optgroup>`).join("")}
      </select>
      <button class="copy-btn" id="game-add-btn">+ Add unit</button>
    </div>`;
}

function gameCardHtml(u, i) {
  const unit = gameUnitOptions(u.unit_id) || { name: u.unit_id, sizes: [], wargear: [] };
  const sizes = gameSizes(unit);
  const idx = sizes.indexOf(u.models);
  return `
    <article class="edit-card" data-g="${i}">
      <div class="edit-top">
        <strong>${esc(unit.name)}</strong> <small class="muted">${esc(unit.section || "")}</small>
        <span class="edit-pts" data-gpts="${i}"></span>
        <button class="copy-btn edit-remove" data-gact="remove" title="Remove this unit">✕</button>
      </div>
      <div class="edit-row">
        <span class="edit-label">Models</span>
        <button class="step-btn" data-gact="smaller" ${idx <= 0 ? "disabled" : ""}>−</button>
        <span class="count-val">${esc(u.models)}</span>
        <button class="step-btn" data-gact="bigger" ${idx < 0 || idx >= sizes.length - 1 ? "disabled" : ""}>+</button>
        ${unit.character ? `<button class="chip${u.is_warlord ? " active" : ""}" data-gact="warlord">👑 Warlord</button>` : ""}
      </div>
      ${(unit.wargear || []).map(w => {
        const n = u.wargear[w.id] || 0;
        const limit = gameWargearLimit(w, u.models);
        return `<div class="edit-row wg-row${n ? " chosen" : ""}">
          <span class="wg-name">${esc(w.name)} <small>${w.points ? `+${w.points} pts · ` : ""}0–${limit}</small></span>
          <button class="step-btn" data-gact="wg-less" data-wid="${esc(w.id)}" ${n <= 0 ? "disabled" : ""}>−</button>
          <span class="count-val">${n}</span>
          <button class="step-btn" data-gact="wg-more" data-wid="${esc(w.id)}" ${n >= limit ? "disabled" : ""}>+</button>
        </div>`;
      }).join("")}
    </article>`;
}

async function checkGameList() {
  if (!gameEdit) return;
  const seq = ++gameCheckSeq;
  const res = await fetch("/api/game-lists/check", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ faction_id: gameEdit.factionId, roster: gameEdit.roster,
                           points_limit: gameEdit.pointsLimit, organisation: gameEdit.organisation }),
  });
  const r = await readJson(res);
  if (seq !== gameCheckSeq || !gameEdit) return;
  const status = document.getElementById("game-status");
  if (!res.ok) { status.textContent = "⚠ " + (r.detail || res.statusText); return; }
  gameEdit.result = r;
  status.innerHTML = `<strong style="color:${r.valid ? "#10b981" : "#f87171"}">${esc(r.total_points)}${r.points_limit ? ` / ${esc(r.points_limit)}` : ""} pts</strong> · `
    + (r.valid ? "✓ legal" : `⚠ ${r.errors.length} problem${r.errors.length === 1 ? "" : "s"}`);
  document.getElementById("game-problems").innerHTML = r.errors.length
    ? `<div class="warn-box"><ul>${r.errors.map(e => `<li>${esc(e)}</li>`).join("")}</ul></div>` : "";
  document.getElementById("game-slots").innerHTML = r.slots.map(s =>
    `<span class="slot${s.used < s.min || s.used > s.max ? " off" : ""}">${esc(s.section)} ${s.used} <small>(${s.min}–${s.max})</small></span>`).join("");
  r.units.forEach((u, i) => {
    const el = document.querySelector(`[data-gpts="${i}"]`);
    if (el) el.textContent = `${u.points} pts`;
  });
}

function gameEditorChanged() {
  renderGameListEditor();
  checkGameList();
}

document.getElementById("lists-output").addEventListener("click", async e => {
  if (!gameEdit) return;
  if (e.target.id === "game-add-btn") {
    const unitId = document.getElementById("game-add-unit").value;
    const unit = gameUnitOptions(unitId);
    if (!unit) return;
    gameEdit.roster.units.push({ unit_id: unitId, models: gameSizes(unit)[0] || 1, is_warlord: false, wargear: {} });
    return gameEditorChanged();
  }
  if (e.target.id === "game-list-cancel") {
    gameEdit = null;
    return showSavedLists();
  }
  if (e.target.id === "game-list-save") return saveGameList();
  const el = e.target.closest("[data-gact]");
  const card = e.target.closest("[data-g]");
  if (!el || !card) return;
  const i = Number(card.dataset.g);
  const u = gameEdit.roster.units[i];
  const unit = gameUnitOptions(u.unit_id) || { sizes: [], wargear: [] };
  const act = el.dataset.gact;
  if (act === "remove") gameEdit.roster.units.splice(i, 1);
  if (act === "smaller" || act === "bigger") {
    const sizes = gameSizes(unit);
    const idx = sizes.indexOf(u.models) + (act === "bigger" ? 1 : -1);
    if (idx >= 0 && idx < sizes.length) u.models = sizes[idx];
    (unit.wargear || []).forEach(w => {      // keep wargear within the new size's limits
      if (u.wargear[w.id]) u.wargear[w.id] = Math.min(u.wargear[w.id], gameWargearLimit(w, u.models));
    });
  }
  if (act === "warlord") {
    const on = !u.is_warlord;
    gameEdit.roster.units.forEach(x => { x.is_warlord = false; });
    u.is_warlord = on;
  }
  if (act === "wg-more" || act === "wg-less") {
    const id = el.dataset.wid;
    u.wargear[id] = Math.max(0, (u.wargear[id] || 0) + (act === "wg-more" ? 1 : -1));
  }
  gameEditorChanged();
});

document.getElementById("lists-output").addEventListener("change", e => {
  if (!gameEdit) return;
  if (e.target.id === "game-points") { gameEdit.pointsLimit = Math.max(0, Number(e.target.value) || 0); checkGameList(); }
  if (e.target.id === "game-org") { gameEdit.organisation = e.target.value || null; checkGameList(); }
});

async function saveGameList() {
  await checkGameList();
  const r = gameEdit && gameEdit.result;
  if (!r || !r.units.length) return;
  const res = await fetch("/api/lists", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ faction_id: gameEdit.factionId, points_limit: gameEdit.pointsLimit,
                           edited_from: gameEdit.editedFrom, result: r }),
  });
  const saved = await readJson(res);
  if (!res.ok) { alert("Could not save: " + (saved.detail || res.statusText)); return; }
  gameEdit = null;
  openSavedList(saved.id);
}

function renderGameList(entry, out) {
  const r = entry.result;
  const order = (r.slots || []).map(s => s.section.toLowerCase());
  const rank = sec => { const i = order.indexOf((sec || "").toLowerCase()); return i < 0 ? order.length : i; };
  const units = [...r.units].sort((a, b) => rank(a.section) - rank(b.section) || byAppName(a.name, b.name));
  let html = `${savedListBar()}
    <div class="roster-header">
      <div>
        <h2 style="margin:0; font-size:1.2rem;">${esc(r.game_name)}${r.organisation_name ? ` · ${esc(r.organisation_name)}` : ""}</h2>
        <div class="edit-status"><strong style="color:${r.valid ? "#10b981" : "#f87171"}">${esc(r.total_points)}${r.points_limit ? ` / ${esc(r.points_limit)}` : ""} pts</strong>
          · ${r.valid ? "✓ legal" : `⚠ ${r.errors.length} problem${r.errors.length === 1 ? "" : "s"}`}</div>
      </div>
      <div class="edit-actions">
        <button class="copy-btn" id="game-list-copy">📋 Copy list</button>
        <button class="copy-btn" id="game-list-edit">✏️ Edit</button>
      </div>
    </div>
    ${(r.slots || []).length ? `<div class="game-slots">${r.slots.map(s => `<span class="slot${s.used < s.min || s.used > s.max ? " off" : ""}">${esc(s.section)} ${s.used} <small>(${s.min}–${s.max})</small></span>`).join("")}</div>` : ""}
    ${r.errors.length ? `<div class="warn-box"><ul>${r.errors.map(e => `<li>${esc(e)}</li>`).join("")}</ul></div>` : ""}`;
  let section = null;
  html += `<div class="roster-cards">`;
  units.forEach(u => {
    if ((u.section || "Units") !== section) {
      section = u.section || "Units";
      html += `</div><h3 class="roster-section">${esc(section)}</h3><div class="roster-cards">`;
    }
    html += `<article class="roster-card game-card">
      <div class="edit-top"><strong>${esc(u.models)}× ${esc(u.name)}</strong>${u.is_warlord ? ` <span class="badge">👑 Warlord</span>` : ""}
        <span class="edit-pts">${esc(u.points)} pts</span></div>
      ${u.wargear.length ? `<div class="wg-fixed">⚔️ ${u.wargear.map(w => `${w.count}x ${esc(w.name)}`).join(", ")}</div>` : ""}
    </article>`;
  });
  html += `</div>`;
  out.innerHTML = html;
  document.getElementById("game-list-copy").onclick = async () => {
    const ok = await copyText(r.text);
    if (!ok) showCopyFallback(r.text);
  };
  document.getElementById("game-list-edit").onclick = () => startGameList(entry.faction_id, entry);
}

// --- The player's own unit list (armies of other games) --------------------------
function isGameArmy(factionId) {
  return !!(allFactions.find(f => f.id === factionId) || {}).game;
}

function addOwnUnitButton() {
  const btn = document.createElement("button");
  btn.className = "primary-btn add-own-unit";
  btn.textContent = "+ Add unit";
  btn.addEventListener("click", () => openOwnUnitDialog(null));
  return btn;
}

let ownUnitEditing = null;   // unit_id, or null for a new unit

function ownUnitSize() {
  const num = id => Math.max(0, Number(document.getElementById(id).value) || 0);
  const min = Math.max(1, num("own-unit-min"));
  return { min, max: Math.max(min, num("own-unit-max")), points: num("own-unit-points"),
           per_model: num("own-unit-per-model") };
}

function openOwnUnitDialog(unitId) {
  const u = allUnits.find(x => x.unit_id === unitId) || { name: "", section: "", points: "" };
  ownUnitEditing = unitId;
  document.getElementById("own-unit-title").textContent = unitId ? "Change unit" : "Add a unit";
  document.getElementById("own-unit-name").value = u.name;
  document.getElementById("own-unit-section").value = u.section || "";
  const size = (u.sizes && u.sizes[0]) || { min: 1, max: 1, points: 0, per_model: 0 };
  document.getElementById("own-unit-min").value = size.min;
  document.getElementById("own-unit-max").value = size.max;
  document.getElementById("own-unit-points").value = size.points;
  document.getElementById("own-unit-per-model").value = size.per_model;
  document.getElementById("own-unit-sections").innerHTML = [...new Set(allUnits.map(x => x.section).filter(Boolean))]
    .map(s => `<option value="${esc(s)}"></option>`).join("");
  document.getElementById("own-unit-delete").hidden = !unitId;
  document.getElementById("own-unit-error").textContent = "";
  document.getElementById("own-unit-dialog").showModal();
  document.getElementById("own-unit-name").focus();
}

document.getElementById("units-list").addEventListener("click", e => {
  const btn = e.target.closest("[data-edit-unit]");
  if (btn) openOwnUnitDialog(btn.dataset.editUnit);
});

document.getElementById("own-unit-form").addEventListener("submit", async e => {
  e.preventDefault();
  const army = encodeURIComponent(currentFaction);
  const url = "/api/catalogue/" + army + (ownUnitEditing ? "/" + encodeURIComponent(ownUnitEditing) : "");
  const res = await fetch(url, {
    method: ownUnitEditing ? "PUT" : "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name: document.getElementById("own-unit-name").value,
      section: document.getElementById("own-unit-section").value,
      sizes: [ownUnitSize()],
    }),
  });
  const data = await readJson(res);
  if (!res.ok) {
    document.getElementById("own-unit-error").textContent =
      typeof data.detail === "string" ? data.detail : "Could not save the unit.";
    return;
  }
  document.getElementById("own-unit-dialog").close();
  await loadUnits(currentFaction);
});

document.getElementById("own-unit-delete").addEventListener("click", async () => {
  const u = allUnits.find(x => x.unit_id === ownUnitEditing);
  if (!u || !confirm(`Remove ${u.name} and its counts from this army?`)) return;
  await fetch(`/api/catalogue/${encodeURIComponent(currentFaction)}/${encodeURIComponent(u.unit_id)}`, { method: "DELETE" });
  document.getElementById("own-unit-dialog").close();
  await loadUnits(currentFaction);
});

document.getElementById("own-unit-cancel").addEventListener("click", () =>
  document.getElementById("own-unit-dialog").close());

document.getElementById("new-army-cancel").addEventListener("click", () => {
  document.getElementById("new-army-dialog").close();
});

document.getElementById("new-army-form").addEventListener("submit", async e => {
  e.preventDefault();
  const error = document.getElementById("new-army-error");
  try {
    const res = await fetch("/api/custom-factions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(newArmyKind === "game"
        ? { name: document.getElementById("new-army-name").value, game: document.getElementById("new-army-game").value,
            game_faction: document.getElementById("new-army-game-faction").value }
        : { name: document.getElementById("new-army-name").value, base: document.getElementById("new-army-base").value })
    });
    const data = await readJson(res);
    if (!res.ok) {
      error.textContent = typeof data.detail === "string" ? data.detail : "Could not create the army.";
      return;
    }
    document.getElementById("new-army-dialog").close();
    await populateFactionDropdowns(true);
    const sel = document.getElementById("faction-select");
    sel.value = data.id;
    rememberField("faction-select");
    currentFaction = data.id;
    await loadUnits(data.id);
    updateArmyButtons();
  } catch (err) {
    error.textContent = err.message;
  }
});

// --- Moving a collection to another army with the same models ------------------
document.getElementById("move-army-btn").addEventListener("click", async () => {
  const source = document.getElementById("faction-select").value;
  const f = allFactions.find(x => x.id === source) || {};
  const targets = await (await fetch("/api/inventory/move-targets/" + encodeURIComponent(source))).json();
  const select = document.getElementById("move-target");
  select.innerHTML = targets.map(t => `<option value="${esc(t.id)}">${esc(t.name)}</option>`).join("");
  document.getElementById("move-error").textContent = targets.length ? "" :
    "No other army uses these models yet. Create one with “+ New army” (e.g. a successor chapter), then move.";
  document.getElementById("move-note").textContent =
    `All ${f.total_models || 0} models of ${f.name || source} (counts, glued loadouts, notes, stars) move over and are `
    + "added to what the other army already has. Units the other army can't field stay here.";
  document.getElementById("move-dialog").showModal();
});

document.getElementById("move-cancel").addEventListener("click", () => document.getElementById("move-dialog").close());

document.getElementById("move-form").addEventListener("submit", async e => {
  e.preventDefault();
  const source = document.getElementById("faction-select").value;
  const target = document.getElementById("move-target").value;
  if (!target) return;
  const res = await fetch("/api/inventory/move", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source, target, notebook: document.getElementById("move-notebook").checked }),
  });
  const out = await readJson(res);
  if (!res.ok) {
    document.getElementById("move-error").textContent = out.detail || res.statusText;
    return;
  }
  document.getElementById("move-dialog").close();
  await populateFactionDropdowns(true);
  const sel = document.getElementById("faction-select");
  sel.value = target;
  rememberField("faction-select");
  currentFaction = target;
  await loadUnits(target);
  updateArmyButtons();
  const targetName = (allFactions.find(x => x.id === target) || {}).name || target;
  alert(`Moved ${out.units} units (${out.models} models) to ${targetName}`
    + (out.notebook ? ", with the hobby notebook" : "")
    + (out.stayed.length ? `.\nStayed behind (not allowed there): ${out.stayed.join(", ")}` : ".")
    + "\nThe state before the move is kept as a snapshot in ⚙️ Data, in case you want it back.");
});

document.getElementById("delete-army-btn").addEventListener("click", async () => {
  const sel = document.getElementById("faction-select");
  const f = allFactions.find(x => x.id === sel.value);
  if (!f || !f.custom) return;
  if (!confirm(`Delete "${f.name}" and its whole collection (${f.total_models} models)? This can't be undone.`)) return;
  const res = await fetch("/api/custom-factions/" + encodeURIComponent(f.id), { method: "DELETE" });
  if (!res.ok) {
    alert("Could not delete: " + ((await readJson(res)).detail || res.statusText));
    return;
  }
  await populateFactionDropdowns(true);
  sel.value = f.base;
  if (!sel.value && sel.options.length) sel.selectedIndex = 0;
  rememberField("faction-select");
  currentFaction = sel.value;
  await loadUnits(sel.value);
  updateArmyButtons();
});
document.getElementById("builder-faction").addEventListener("change", e => loadMetaForBuilderFaction(e.target.value));
document.getElementById("search-input").addEventListener("input", render);
document.getElementById("refresh-models-btn").addEventListener("click", loadModels);
document.getElementById("llm-provider").addEventListener("change", loadModels);
document.getElementById("ollama-url").addEventListener("change", loadModels);
document.getElementById("openai-url").addEventListener("change", loadModels);
document.getElementById("filter-owned-btn").addEventListener("click", e => {
  onlyOwned = !onlyOwned;
  e.target.classList.toggle("active", onlyOwned);
  render();
});
