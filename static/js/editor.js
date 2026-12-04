// The list editor: units, picker, setup, wargear, saving.
// Part of the app's script, split into files that load in order (see index.html);
// top-level code may only use what an earlier file (or this one) defines.

// --- Manual editing of a list ------------------------------------------------------
// The app checks every change with the same rules as generated lists
// (/api/validate); no AI involved. Saving keeps the edit as a new list.
let editState = null;
const editorOptionsCache = {};

async function editorOptions(factionId) {
  if (!editorOptionsCache[factionId]) {
    editorOptionsCache[factionId] = await (await fetch("/api/editor-options/" + encodeURIComponent(factionId))).json();
  }
  return editorOptionsCache[factionId];
}

function rosterFromResult(r) {
  return {
    detachments: (r.detachments || []).map(d => d.name),
    units: (r.units || []).map(u => ({
      unit_id: u.unit_id, models: u.models, is_warlord: !!u.is_warlord,
      enhancement: u.enhancement ? u.enhancement.name : null,
      attached_to: u.attached_to || null, loadout: u.loadout || "", role: u.role || "",
      // wargear chosen in the editor ({id: count}); the rest is filled in by the check
      wargear: u.wargear && u.wargear.choices && Object.keys(u.wargear.choices).length ? { ...u.wargear.choices } : null,
    })),
  };
}

async function startEditing() {
  if (!lastGeneratedRoster || !lastGenerateParams) return;
  const out = listOut;
  let options;
  try {
    options = await editorOptions(lastGenerateParams.faction_id);
  } catch (err) {
    alert("Could not load the editor: " + err.message);
    return;
  }
  editState = {
    factionId: lastGenerateParams.faction_id,
    opponent: lastGenerateParams.opponent_faction,
    inventoryMode: lastGenerateParams.inventory_mode || "shopping",
    pointsLimit: lastGeneratedRoster.points_limit || 2000,
    disposition: lastGeneratedRoster.force_disposition || null,
    original: lastGeneratedRoster,
    editedFrom: currentSaved ? currentSaved.id : null,
    roster: rosterFromResult(lastGeneratedRoster),
    result: lastGeneratedRoster,
    options,
    timer: null,
  };
  renderEditor(out);
  validateEdit();
}

// Sizes the stepper offers: the largest size of each points tier (6-10 Immortals cost
// the same, so 5 -> 10), plus the current size if it lies in between.
function stepSizes(opt, current) {
  const tops = (opt.tiers || []).map(t => t.max);
  const sizes = tops.length ? tops : (opt.sizes || []);
  return [...new Set([...sizes, current])].filter(n => n != null).sort((a, b) => a - b);
}

function editCardHtml(u, i) {
  const opt = editState.options.units[u.unit_id] || { name: u.unit_id, sizes: [u.models], leads: [], keywords: "" };
  const isCharacter = /character/i.test(opt.keywords || "");
  const enhs = editState.options.enhancements.filter(e => editState.roster.detachments.includes(e.detachment));
  const leadTargets = [...new Set(editState.roster.units.map(x => x.unit_id))]
    .filter(id => (opt.leads || []).includes(id));
  const sizes = stepSizes(opt, u.models);
  const sizeIdx = sizes.indexOf(u.models);
  return `
    <article class="edit-card" data-i="${i}">
      <div class="edit-top">
        <strong>${esc(opt.name)}</strong>
        <span class="edit-pts" data-pts="${i}"></span>
        <button class="copy-btn edit-remove" data-act="remove" title="Remove this unit">✕</button>
      </div>
      <div class="edit-row">
        <span class="edit-label">Models</span>
        <button class="step-btn" data-act="smaller" ${sizeIdx <= 0 ? "disabled" : ""}>−</button>
        <span class="count-val">${esc(u.models)}</span>
        <button class="step-btn" data-act="bigger" ${sizeIdx < 0 || sizeIdx >= sizes.length - 1 ? "disabled" : ""}>+</button>
        ${opt.warlord_eligible ? `<button class="chip${u.is_warlord ? " active" : ""}" data-act="warlord">👑 Warlord</button>` : ""}
      </div>
      ${isCharacter && enhs.length ? `
        <label class="edit-field">Enhancement
          <select data-act="enhancement">
            <option value="">— none —</option>
            ${enhs.map(e => `<option value="${esc(e.name)}" ${u.enhancement === e.name ? "selected" : ""}>${esc(e.name)} (+${e.points})${e.restrictions ? ` · only ${esc(e.restrictions)}` : ""}</option>`).join("")}
          </select>
        </label>` : ""}
      ${leadTargets.length || u.attached_to ? `
        <label class="edit-field">Leads
          <select data-act="lead">
            <option value="">— nobody —</option>
            ${leadTargets.map(id => `<option value="${esc(id)}" ${u.attached_to === id ? "selected" : ""}>${esc((editState.options.units[id] || {}).name || id)}</option>`).join("")}
          </select>
        </label>` : ""}
      <div class="wg-edit" data-wg="${i}"></div>
      <label class="edit-field wg-free" data-wg-free="${i}">Wargear
        <input type="text" data-act="loadout" value="${esc(u.loadout)}" placeholder="e.g. Gauss cannon">
      </label>
    </article>`;
}

function renderEditor(out) {
  out.innerHTML = `
    <div class="roster-header">
      <div>
        <h2 id="edit-title" style="margin:0; font-size:1.2rem;">✏️ ${esc(editState.roster.detachments.join(" + ") || "New list")}</h2>
        <div id="edit-status" class="edit-status">Checking…</div>
      </div>
      <div class="edit-actions">
        <button class="primary-btn" id="edit-save">💾 Save as new list</button>
        <button class="copy-btn" id="edit-cancel">Cancel</button>
      </div>
    </div>
    ${editSetupHtml()}
    <div id="edit-problems"></div>
    <div class="edit-cards">${editState.roster.units.map(editCardHtml).join("")}</div>
    <button class="copy-btn add-unit-btn" id="add-unit-btn">＋ Add unit</button>`;
}

// --- Adding units: a searchable picker with the collection status ------------
let pickerUnits = [];

async function openUnitPicker() {
  const dialog = document.getElementById("unit-picker");
  try {
    // Units of this army with the player's counts (the same data as the inventory).
    pickerUnits = await (await fetch("/api/units/" + encodeURIComponent(editState.factionId))).json();
  } catch (err) {
    alert("Could not load the units: " + err.message);
    return;
  }
  pickerUnits = pickerUnits.filter(u => editState.options.units[u.unit_id]);  // the units the army may field
  document.getElementById("picker-search").value = "";
  renderPicker();
  dialog.showModal();
}

function pickerStock(u) {
  const parts = [];
  if (u.battle_ready) parts.push(`${u.battle_ready} battle ready`);
  if (u.built) parts.push(`${u.built} built`);
  if (u.owned) parts.push(`${u.owned} on sprue`);
  return parts.join(", ");
}

function renderPicker() {
  const q = document.getElementById("picker-search").value.toLowerCase();
  const onlyOwned = document.getElementById("picker-owned").checked;
  const owned = u => u.battle_ready + u.built + u.owned;
  const rows = pickerUnits
    .filter(u => (!q || u.name.toLowerCase().includes(q) || (u.keywords || "").toLowerCase().includes(q))
      && (!onlyOwned || owned(u) > 0));
  // In the GW app's order: characters, battleline, ... ; alphabetical within a section.
  const row = u => `
    <button class="picker-row" data-add="${esc(u.unit_id)}">
      <span class="picker-name">${u.core ? "★ " : ""}${u.banned ? "🚫 " : ""}${esc(u.name)}</span>
      <span class="picker-meta">${esc(shortPoints(u.points))}${pickerStock(u) ? " · " + esc(pickerStock(u)) : ""}</span>
    </button>`;
  const html = APP_SECTIONS.map(section => {
    const items = rows.filter(u => sectionOf(u.keywords) === section).sort((a, b) => byAppName(a.name, b.name));
    return items.length ? `<h3 class="roster-section">${APP_SECTION_TITLES[section]} <small>${items.length}</small></h3>${items.map(row).join("")}` : "";
  }).join("");
  document.getElementById("picker-list").innerHTML = html || `<p class="data-note">No units match.</p>`;
}

function addUnit(unitId) {
  const opt = editState.options.units[unitId];
  editState.roster.units.push({
    unit_id: unitId, models: stepSizes(opt, null)[0] ?? opt.sizes[0], is_warlord: false,
    enhancement: null, attached_to: null, loadout: "", role: "",
  });
  document.getElementById("unit-picker").close();
  rerenderEditCards();
  // Show the new card.
  const cards = document.querySelectorAll(".edit-card");
  if (cards.length) cards[cards.length - 1].scrollIntoView({ behavior: "smooth", block: "center" });
}

document.getElementById("picker-search").addEventListener("input", renderPicker);
document.getElementById("picker-owned").addEventListener("change", renderPicker);
document.getElementById("picker-close").addEventListener("click", () => document.getElementById("unit-picker").close());
document.getElementById("picker-list").addEventListener("click", e => {
  const row = e.target.closest("[data-add]");
  if (row) addUnit(row.dataset.add);
});

// --- Starting an empty list from the army setup ----------------------------------
// A new list: points, detachments and Force Disposition are set in the editor.
// If the builder's army setup already has detachments for this army, start from them.
async function startNewList(factionId = listsFactionId()) {
  const out = listOut;
  let options;
  try {
    options = await editorOptions(factionId);
  } catch (err) {
    out.innerHTML = `<div class="warn-box">Could not load the editor: ${esc(err.message)}</div>`;
    return;
  }
  const sameArmy = setup.factionId === factionId;
  lastGenerateParams = {
    provider: currentProvider(), ollama_url: currentLlmUrl(),
    think: document.getElementById("ollama-think").checked,
    model: document.getElementById("ollama-model").value,
    faction_id: factionId,
    opponent_faction: document.getElementById("opponent-faction").value,
    inventory_mode: document.getElementById("inventory-mode").value,
  };
  currentSaved = null;
  editState = {
    factionId, opponent: lastGenerateParams.opponent_faction,
    inventoryMode: lastGenerateParams.inventory_mode,
    pointsLimit: pointsLimit(),
    disposition: sameArmy ? chosenDisposition : null,
    original: null, editedFrom: null,
    roster: { detachments: sameArmy ? [...chosenDetachments] : [], units: [] },
    result: null, options, timer: null,
  };
  renderEditor(out);
  if (window.matchMedia("(max-width: 850px)").matches) out.scrollIntoView({ behavior: "smooth", block: "start" });
  validateEdit();
  if (editState.roster.detachments.length) openUnitPicker();
}

// --- The editor's own setup: points, detachments, Force Disposition ---------------
function editBudget() {
  return editState.pointsLimit <= 1000 ? 2 : 3;  // Incursion / Strike Force, as on the server
}

function editSetupHtml() {
  const dets = editState.options.detachments || [];
  const chosen = editState.roster.detachments;
  const used = dets.filter(d => chosen.includes(d.name)).reduce((n, d) => n + d.dp, 0);
  const offered = [...new Set(dets.filter(d => chosen.includes(d.name)).flatMap(d => d.dispositions))];
  return `
    <div class="edit-setup">
      <label class="edit-field edit-points">Points
        <input type="number" id="edit-points" value="${esc(editState.pointsLimit)}" step="250" min="250" max="5000">
      </label>
      <div class="edit-field">Detachments <small>${used} of ${editBudget()} DP</small>
        <div class="chips">${dets.map(d => {
          const on = chosen.includes(d.name);
          return `<button class="chip${on ? " active" : ""}" data-edit-det="${esc(d.name)}"
            ${!on && used + d.dp > editBudget() ? "disabled" : ""}>${esc(d.name)} <small>${d.dp} DP</small></button>`;
        }).join("")}</div>
      </div>
      ${offered.length ? `
        <label class="edit-field">Force Disposition
          <select id="edit-disposition">
            <option value="">Any</option>
            ${offered.map(fd => `<option value="${esc(fd)}" ${editState.disposition === fd ? "selected" : ""}>${esc(prettyDisposition(fd))}</option>`).join("")}
          </select>
        </label>` : ""}
    </div>`;
}

function refreshEditSetup() {
  const box = document.querySelector(".edit-setup");
  if (box) box.outerHTML = editSetupHtml();
  const title = document.getElementById("edit-title");
  if (title) title.textContent = "✏️ " + (editState.roster.detachments.join(" + ") || "New list");
}

// Detachment chips. Returns true if the click was handled here.
function editSetupClick(e) {
  const chipEl = e.target.closest("[data-edit-det]");
  if (!chipEl || chipEl.disabled || !editState) return false;
  const name = chipEl.dataset.editDet;
  const dets = editState.roster.detachments;
  editState.roster.detachments = dets.includes(name) ? dets.filter(n => n !== name) : [...dets, name];
  refreshEditSetup();
  rerenderEditCards();   // the enhancement choices depend on the detachments
  return true;
}

// Points and Force Disposition. Returns true if the change was handled here.
function editSetupChange(e) {
  if (!editState) return false;
  if (e.target.id === "edit-points") {
    editState.pointsLimit = parseInt(e.target.value, 10) || 2000;
    // Fewer DP at Incursion: drop detachments from the end until they fit.
    const dets = editState.options.detachments || [];
    const dp = () => dets.filter(d => editState.roster.detachments.includes(d.name)).reduce((n, d) => n + d.dp, 0);
    while (editState.roster.detachments.length && dp() > editBudget()) editState.roster.detachments.pop();
    refreshEditSetup();
    rerenderEditCards();
    return true;
  }
  if (e.target.id === "edit-disposition") {
    editState.disposition = e.target.value || null;
    scheduleValidate();
    return true;
  }
  return false;
}

function rerenderEditCards() {
  document.querySelector(".edit-cards").innerHTML = editState.roster.units.map(editCardHtml).join("");
  validateEdit();
}

// --- Wargear: steppers for the real choices ------------------------------------------
// The rules data knows, per squad size, how few and how many of each item a legal
// loadout carries. Items with a range get a stepper; the check fills in the rest
// (e.g. 2 Plasmacytes -> the other 4 Skorpekhs keep their standard weapons).
const wargearBoundsCache = new Map();

async function wargearBounds(unitId, models) {
  const key = `${editState.factionId}|${unitId}|${models}`;
  if (!wargearBoundsCache.has(key)) {
    wargearBoundsCache.set(key, fetch(`/api/wargear/${encodeURIComponent(editState.factionId)}/${encodeURIComponent(unitId)}?models=${models}`)
      .then(r => r.ok ? r.json() : { items: [], choosable: false })
      .catch(() => ({ items: [], choosable: false })));
  }
  return wargearBoundsCache.get(key);
}

function shownWargearCount(i, item) {
  const u = editState.roster.units[i];
  if (u.wargear && item.id in u.wargear) return u.wargear[item.id];
  const r = editState.result && (editState.result.units || [])[i];
  if (r && r.unit_id === u.unit_id && r.wargear && r.wargear.counts) return r.wargear.counts[item.id] || 0;
  return item.base;
}

async function fillWargear() {
  if (!editState) return;
  await Promise.all(editState.roster.units.map(async (u, i) => {
    const el = document.querySelector(`[data-wg="${i}"]`);
    if (!el) return;
    const b = await wargearBounds(u.unit_id, u.models);
    if (!editState || editState.roster.units[i] !== u) return;
    const free = document.querySelector(`[data-wg-free="${i}"]`);
    if (!b.items.length) { el.innerHTML = ""; return; }   // no data: free text only
    if (free) free.hidden = true;
    // Whole-unit switches replace the steppers of their items.
    const switched = new Set((b.uniform || []).flatMap(g => g.options.flatMap(o => Object.keys(o.set))));
    const choosable = b.items.filter(it => it.min !== it.max && !switched.has(it.id));
    const count = id => { const it = b.items.find(x => x.id === id); return it ? shownWargearCount(i, it) : 0; };
    const isOn = o => Object.entries(o.set).every(([id, n]) => (n > 0) === (count(id) > 0));
    const fixed = b.items.filter(it => it.min === it.max);
    el.innerHTML = `
      <div class="edit-label">Wargear${u.wargear ? ` <button class="copy-btn wg-reset" data-act="wg-reset" title="Back to the standard loadout">↺ standard</button>` : ""}</div>
      ${(b.uniform || []).map((g, gi) => `
        <div class="edit-row wg-switch" title="${esc(g.model || "The unit")}: all models take the same">
          ${g.options.map((o, oi) => `<button class="chip${isOn(o) ? " active" : ""}" data-act="wg-set" data-wg-g="${gi}" data-wg-o="${oi}">${esc(o.label)}</button>`).join("")}
        </div>`).join("")}
      ${choosable.map(it => {
        const n = shownWargearCount(i, it);
        return `<div class="edit-row wg-row${u.wargear && it.id in u.wargear ? " chosen" : ""}">
          <span class="wg-name">${esc(it.name)} <small>${it.min}–${it.max}</small></span>
          <button class="step-btn" data-act="wg-less" data-wg-id="${esc(it.id)}" data-wg-n="${n}" data-wg-min="${it.min}" ${n <= it.min ? "disabled" : ""}>−</button>
          <span class="count-val">${n}</span>
          <button class="step-btn" data-act="wg-more" data-wg-id="${esc(it.id)}" data-wg-n="${n}" data-wg-max="${it.max}" ${n >= it.max ? "disabled" : ""}>+</button>
        </div>`;
      }).join("")}
      ${fixed.length ? `<div class="wg-fixed">${fixed.map(it => `${it.min}x ${esc(it.name)}`).join(" · ")}</div>` : ""}`;
  }));
}

// After a size change: keep the choices that still fit, drop the rest.
async function clampWargear(u) {
  if (!u.wargear) return;
  const b = await wargearBounds(u.unit_id, u.models);
  const byId = Object.fromEntries(b.items.map(it => [it.id, it]));
  const switched = new Set((b.uniform || []).flatMap(g => g.options.flatMap(o => Object.keys(o.set))));
  for (const [id, n] of Object.entries(u.wargear)) {
    const it = byId[id];
    if (!it) delete u.wargear[id];
    else if (switched.has(id)) u.wargear[id] = n > 0 ? it.max : 0;   // whole-unit choice: all models again
    else u.wargear[id] = Math.max(it.min, Math.min(it.max, n));
  }
  if (!Object.keys(u.wargear).length) u.wargear = null;
}

function scheduleValidate() {
  clearTimeout(editState.timer);
  editState.timer = setTimeout(validateEdit, 250);
}

let validateSeq = 0;

async function validateEdit() {
  if (!editState) return;
  // Quick taps start several checks; only the newest one's answer is shown.
  const seq = ++validateSeq;
  const status = document.getElementById("edit-status");
  try {
    const res = await fetch("/api/validate", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        faction_id: editState.factionId, points_limit: editState.pointsLimit,
        inventory_mode: editState.inventoryMode, force_disposition: editState.disposition,
        roster: editState.roster,
      }),
    });
    const r = await readJson(res);
    if (seq !== validateSeq || !editState) return;   // a newer check is on its way
    if (!res.ok) {
      status.textContent = "⚠ " + (r.detail || res.statusText);
      return;
    }
    editState.result = r;
    status.innerHTML = `<strong style="color:${r.valid ? "#10b981" : "#f87171"}">${esc(r.total_points)} / ${esc(r.points_limit)} pts</strong> · `
      + (r.valid ? "✓ legal" : `⚠ ${r.errors.length} problem${r.errors.length === 1 ? "" : "s"}`);
    document.getElementById("edit-problems").innerHTML =
      (r.errors.length ? `<div class="warn-box"><ul>${r.errors.map(e => `<li>${esc(e)}</li>`).join("")}</ul></div>` : "")
      + (r.warnings.length ? `<div class="gap-box"><ul>${r.warnings.map(w => `<li>${esc(w)}</li>`).join("")}</ul></div>` : "");
    fillWargear();
    // Points per card (the check keeps the order of the units).
    if ((r.units || []).length === editState.roster.units.length) {
      r.units.forEach((u, i) => {
        const el = document.querySelector(`[data-pts="${i}"]`);
        if (el) el.textContent = `${u.points} pts`;
      });
    }
  } catch (err) {
    status.textContent = "⚠ " + err.message;
  }
}

function editAction(e) {
  const el = e.target.closest("[data-act]");
  const card = e.target.closest(".edit-card");
  if (!el || !card || !editState) return;
  const i = Number(card.dataset.i);
  const u = editState.roster.units[i];
  const opt = editState.options.units[u.unit_id] || { sizes: [u.models] };
  const act = el.dataset.act;
  if (e.type === "click") {
    if (act === "remove") {
      editState.roster.units.splice(i, 1);
      // Nobody can lead a unit that is gone (unless another copy is still there).
      editState.roster.units.forEach(x => {
        if (x.attached_to && !editState.roster.units.some(y => y.unit_id === x.attached_to)) x.attached_to = null;
      });
      return rerenderEditCards();
    }
    if (act === "smaller" || act === "bigger") {
      const sizes = stepSizes(opt, u.models);
      const idx = sizes.indexOf(u.models) + (act === "bigger" ? 1 : -1);
      if (idx >= 0 && idx < sizes.length) u.models = sizes[idx];
      return clampWargear(u).then(rerenderEditCards);
    }
    if (act === "wg-more" || act === "wg-less") {
      const id = el.dataset.wgId;
      const n = Number(el.dataset.wgN) + (act === "wg-more" ? 1 : -1);
      const b = wargearBoundsCache.get(`${editState.factionId}|${u.unit_id}|${u.models}`);
      return Promise.resolve(b).then(bounds => {
        // Items that replace this one (gauss flayer <-> gauss reaper) are released:
        // the check fills them in again, so 20 flayers + 1 reaper becomes 19 + 1.
        const wargear = { ...(u.wargear || {}) };
        for (const group of (bounds && bounds.alternatives) || []) {
          if (group.includes(id)) group.forEach(other => { if (other !== id) delete wargear[other]; });
        }
        wargear[id] = n;
        u.wargear = wargear;
        rerenderEditCards();
      });
    }
    if (act === "wg-set") {
      const key = `${editState.factionId}|${u.unit_id}|${u.models}`;
      return wargearBoundsCache.get(key).then(b => {
        const o = b.uniform[Number(el.dataset.wgG)].options[Number(el.dataset.wgO)];
        u.wargear = { ...(u.wargear || {}), ...o.set };
        rerenderEditCards();
      });
    }
    if (act === "wg-reset") {
      u.wargear = null;
      u.loadout = "";   // else the old text would be read in again
      return rerenderEditCards();
    }
    if (act === "warlord") {
      const on = !u.is_warlord;
      editState.roster.units.forEach(x => { x.is_warlord = false; });
      u.is_warlord = on;
      return rerenderEditCards();
    }
  } else if (e.type === "change" || e.type === "input") {
    if (act === "enhancement") u.enhancement = el.value || null;
    else if (act === "lead") u.attached_to = el.value || null;
    else if (act === "loadout") { u.loadout = el.value; return; }  // free text: not part of the rules check
    scheduleValidate();
  }
}

const editorClick = e => {
  if (!editState) return;
  if (e.target.id === "edit-cancel") {
    const original = editState.original;
    editState = null;
    if (original) return renderRoster(original, listOut);
    return showSavedLists();  // a new list that was never saved
  }
  if (e.target.id === "add-unit-btn") return openUnitPicker();
  if (e.target.id === "edit-save") return saveEdit();
  if (editSetupClick(e)) return;
  editAction(e);
};
// Saved lists, list view and editor work in both panels.
for (const panel of ["roster-output", "lists-output"]) {
  const el = document.getElementById(panel);
  el.addEventListener("click", () => { listOut = el; }, true);   // act where the user is
  el.addEventListener("click", savedListsClick);
  el.addEventListener("click", editorClick);
  el.addEventListener("change", e => { if (!editSetupChange(e)) editAction(e); });
  el.addEventListener("input", e => {
    if (e.target.dataset && e.target.dataset.act === "loadout") editAction(e);
  });
}

async function saveEdit() {
  const r = editState.result;
  if (!r || !(r.units || []).length) return;
  // Keep wargear typed as free text, for units without wargear data; checked
  // wargear (steppers, switches) is already in the result's loadout line.
  (r.units || []).forEach((u, i) => {
    if (editState.roster.units[i] && !u.wargear) u.loadout = editState.roster.units[i].loadout;
  });
  const res = await fetch("/api/lists", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      faction_id: editState.factionId, opponent_faction: editState.opponent,
      points_limit: editState.pointsLimit, inventory_mode: editState.inventoryMode,
      edited_from: editState.editedFrom, result: r,
    }),
  });
  const saved = await readJson(res);
  if (!res.ok) {
    alert("Could not save: " + (saved.detail || res.statusText));
    return;
  }
  editState = null;
  openSavedList(saved.id);
}

function renderRoster(data, out) {
  lastGeneratedRoster = data;
  let html = savedListBar() + `
    <div class="roster-header">
      <div>
        <h2 style="margin:0; font-size:1.2rem;">${esc(detachmentLabel(data))}${data.detachment_meta_rank ? ` <span class="badge badge-meta" title="Rank among the faction's proven detachments in the meta briefing">META #${esc(data.detachment_meta_rank)}</span>` : ""}</h2>
        <div id="explain-detachment" style="font-size:0.85rem; margin-top:4px;"></div>
        <div style="font-size:0.85rem; color:var(--muted); margin-top:4px;">
          Points: <strong style="color:${data.valid ? "#10b981" : "#f87171"};">${esc(data.total_points)} / ${esc(data.points_limit)}</strong>
          (${esc([prettyBattleSize(data.battle_size), data.force_disposition && prettyDisposition(data.force_disposition),
                  data.attempts && `${data.attempts} ${data.attempts === 1 ? "attempt" : "attempts"}`].filter(Boolean).join(", "))})
        </div>
      </div>
      <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:flex-start;">
        <button class="copy-btn" onclick="copyRosterText()">📋 Copy List</button>
        ${(data.units || []).length ? `<button class="copy-btn" onclick="openGwExport()" title="The list in the GW app's order, to enter it there">📱 For the GW app</button>` : ""}
        ${(data.units || []).length ? `<button class="copy-btn" onclick="startEditing()" title="Change sizes, enhancements, leaders, Warlord; the app checks every change">✏️ Edit</button>` : ""}
        ${(data.units || []).length ? `<button class="copy-btn" id="explain-btn" onclick="explainRoster()" title="Ask the model why this list works and where it is weak (one more model call)">🧠 Explain</button>` : ""}
      </div>
    </div>
  `;

  if (data.errors && data.errors.length > 0) {
    html += `<div class="warn-box"><strong>This list is NOT legal — the model could not fix these issues:</strong><ul>${data.errors.map(w => `<li>${esc(w)}</li>`).join("")}</ul></div>`;
  }
  if (data.warnings && data.warnings.length > 0) {
    html += `<div class="warn-box"><strong>Warnings:</strong><ul>${data.warnings.map(w => `<li>${esc(w)}</li>`).join("")}</ul></div>`;
  }

  if (data.autofill && data.autofill.length > 0) {
    html += `<div class="gap-box"><strong>🧮 Points topped up by the app</strong> (the model's list was legal but short; units marked AUTO were added from the faction's most-taken units):<ul style="margin:8px 0 0 0; padding-left:20px; font-size:0.9rem;">${data.autofill.map(n => `<li>${esc(n)}</li>`).join("")}</ul></div>`;
  }

  if (data.summary && data.summary.units) {
    const s = data.summary;
    const parts = [
      s.core ? `${s.core} from your core ★` : "",
      s.meta ? `${s.meta} meta pick${s.meta > 1 ? "s" : ""}` : "",
      s.auto ? `${s.auto} added by the app` : "",
      s.other ? `${s.other} chosen by the model for this matchup` : "",
    ].filter(Boolean);
    html += `<p class="roster-summary"><strong>${esc(s.units)} units:</strong> ${esc(parts.join(", "))}.</p>`;
  }

  html += `<div id="explain-box"></div>`;

  if (data.strategy) {
    html += `<div class="gameplan"><div class="gameplan-title">🗺️ Game plan</div>${esc(data.strategy)}</div>`;
  }

  // Same order as the GW app: characters (incl. Epic Heroes) first, then battleline,
  // transports, fortifications, other datasheets; alphabetical within a section.
  // Cards keep their index in the list (explanations refer to it).
  const order = APP_SECTIONS;
  const titles = APP_SECTION_TITLES;
  const byName = (a, b) => byAppName(a.u.name, b.u.name);
  const indexed = (data.units || []).map((u, i) => ({ u, i, section: u.section || "OTHER DATASHEETS" }));
  const known = indexed.some(x => x.u.section);
  for (const section of known ? order : ["ALL"]) {
    const items = known ? indexed.filter(x => x.section === section).sort(byName) : indexed;
    if (!items.length) continue;
    if (known) html += `<h3 class="roster-section">${titles[section]} <small>${items.length}</small></h3>`;
    html += `<div class="roster-cards">${items.map(x => rosterCardHtml(x.u, x.i)).join("")}</div>`;
  }

  if (data.gaps && data.gaps.length > 0) {
    html += `<div class="gap-box"><strong>🛠️ Hobby & Shopping Checklist:</strong><ul style="margin:8px 0 0 0; padding-left:20px; font-size:0.9rem;">`;
    data.gaps.forEach(g => {
      const tasks = [];
      if (g.to_paint > 0) tasks.push(`${g.to_paint}× to paint`);
      if (g.to_build > 0) tasks.push(`${g.to_build}× to build & paint`);
      if (g.to_buy > 0) tasks.push(`<strong style="color:#f87171;">${g.to_buy}× to buy</strong>`);
      html += `<li><strong>${esc(g.name)}</strong> (need ${esc(g.needed)}, ready ${esc(g.battle_ready)}): ${tasks.join(", ")}</li>`;
    });
    html += `</ul></div>`;
  }

  out.innerHTML = html;
  loadDatasheets(lastGenerateParams.faction_id, data.units || []);
  if (data.explanation) applyExplanation(data.explanation);
}
