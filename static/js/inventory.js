// 📦 Inventory: notebook (with its Markdown), unit cards, counts, builds.
// Part of the app's script, split into files that load in order (see index.html);
// top-level code may only use what an earlier file (or this one) defines.

// --- A small, safe Markdown renderer for the notebook ------------------------
// Everything is HTML-escaped first, then a subset of Markdown is applied:
// # headings, **bold**, *italic*, `code`, [links](https://...), - lists,
// 1. numbered lists, - [ ] / - [x] checkboxes, > quotes, --- rules,
// and #rrggbb / #rgb colour codes with a swatch.
function mdInline(text) {
  return esc(text)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    // Colour codes get a swatch: "#8b0000" -> [■] #8b0000 (not inside words, URLs or entities)
    .replace(/(^|[^\w&\/])#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-zA-Z])/g,
      '$1<span class="swatch" style="background:#$2"></span>#$2');
}

function renderMarkdown(src) {
  const out = [];
  let list = null;  // "ul" | "ol"
  const closeList = () => { if (list) { out.push(`</${list}>`); list = null; } };
  for (const raw of String(src || "").split("\n")) {
    const line = raw.trimEnd();
    let m;
    if (!line.trim()) { closeList(); continue; }
    if ((m = line.match(/^(#{1,3})\s+(.*)$/))) {
      closeList();
      out.push(`<h${m[1].length + 3}>${mdInline(m[2])}</h${m[1].length + 3}>`);
    } else if (/^(-{3,}|\*{3,})$/.test(line.trim())) {
      closeList();
      out.push("<hr>");
    } else if ((m = line.match(/^\s*[-*]\s+\[([ xX])\]\s+(.*)$/))) {
      if (list !== "ul") { closeList(); out.push('<ul class="md-tasks">'); list = "ul"; }
      const done = m[1].toLowerCase() === "x";
      out.push(`<li class="${done ? "done" : ""}">${done ? "☑" : "☐"} ${mdInline(m[2])}</li>`);
    } else if ((m = line.match(/^\s*[-*]\s+(.*)$/))) {
      if (list !== "ul") { closeList(); out.push("<ul>"); list = "ul"; }
      out.push(`<li>${mdInline(m[1])}</li>`);
    } else if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) {
      if (list !== "ol") { closeList(); out.push("<ol>"); list = "ol"; }
      out.push(`<li>${mdInline(m[1])}</li>`);
    } else if ((m = line.match(/^>\s?(.*)$/))) {
      closeList();
      out.push(`<blockquote>${mdInline(m[1])}</blockquote>`);
    } else {
      closeList();
      out.push(`<p>${mdInline(line)}</p>`);
    }
  }
  closeList();
  return out.join("");
}

// --- Hobby notebook per army: colour scheme, basing, lore, notes -------------
let notebookFaction = "";
let notebookTimer = null;

function notebookFields() {
  return [...document.querySelectorAll("#notebook textarea[data-section]")];
}

function viewOf(textarea) {
  let view = textarea.previousElementSibling;
  if (!view || !view.classList.contains("md-view")) {
    view = document.createElement("div");
    view.className = "md-view";
    view.tabIndex = 0;
    view.title = "Tap to edit";
    textarea.before(view);
    const edit = e => {
      if (e.target.closest("a")) return;  // links open, they don't switch to editing
      showEditor(textarea);
    };
    view.addEventListener("click", edit);
    view.addEventListener("keydown", e => { if (e.key === "Enter") edit(e); });
  }
  return view;
}

// Show the rendered Markdown, or the editor when the section is still empty.
function showView(textarea) {
  const view = viewOf(textarea);
  const empty = !textarea.value.trim();
  view.innerHTML = empty ? "" : renderMarkdown(textarea.value);
  view.hidden = empty;
  textarea.hidden = !empty;
}

function showEditor(textarea) {
  viewOf(textarea).hidden = true;
  textarea.hidden = false;
  autosize(textarea);
  textarea.focus();
}

function autosize(el) {
  el.style.height = "auto";
  el.style.height = Math.max(el.scrollHeight, 60) + "px";
}

function notebookStatus(book) {
  const filled = notebookFields().filter(t => t.value.trim()).length;
  document.getElementById("notebook-status").textContent = book.updated
    ? `${filled} of ${notebookFields().length} sections · last edited ${new Date(book.updated).toLocaleDateString()}`
    : "empty: note your colour scheme and basing for later";
}

async function loadNotebook(factionId) {
  // Don't lose unsaved typing when switching armies.
  if (notebookTimer) {
    clearTimeout(notebookTimer);
    await saveNotebook();
  }
  notebookFaction = factionId;
  try {
    const res = await fetch("/api/notebook/" + encodeURIComponent(factionId));
    const book = await res.json();
    if (notebookFaction !== factionId) return;  // switched again meanwhile
    notebookFields().forEach(t => { t.value = book[t.dataset.section] || ""; showView(t); autosize(t); });
    notebookStatus(book);
  } catch {
    // the notebook is optional; the inventory works without it
  }
}

async function saveNotebook() {
  notebookTimer = null;
  const factionId = notebookFaction;
  const body = Object.fromEntries(notebookFields().map(t => [t.dataset.section, t.value]));
  document.getElementById("notebook-status").textContent = "Saving…";
  try {
    const res = await fetch("/api/notebook/" + encodeURIComponent(factionId), {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    if (factionId === notebookFaction) notebookStatus(await res.json());
  } catch (err) {
    document.getElementById("notebook-status").textContent = "⚠ not saved: " + err.message;
  }
}

notebookFields().forEach(t => t.addEventListener("blur", () => showView(t)));

notebookFields().forEach(t => t.addEventListener("input", () => {
  autosize(t);
  document.getElementById("notebook-status").textContent = "Editing…";
  clearTimeout(notebookTimer);
  notebookTimer = setTimeout(saveNotebook, 800);
}));

document.getElementById("notebook").addEventListener("toggle", e => {
  if (e.target.open) notebookFields().forEach(autosize);  // heights are 0 while closed
});

// The three counts are separate groups of models (painted / built but
// unpainted / still on the sprue). "+" on a later stage promotes a model from
// the stage before it, and only adds a new model when there is none to promote.
// "-" removes a model from that group.
const PROMOTE_FROM = { battle_ready: ["built", "owned"], built: ["owned"], owned: [] };

function stepCount(u, field, delta) {
  if (delta > 0) {
    const source = PROMOTE_FROM[field].find(f => u[f] > 0);
    if (source) u[source] -= 1;
    u[field] += 1;
  } else {
    u[field] = Math.max(0, u[field] - 1);
  }
}

function updateStats() {
  let total = 0, ready = 0, built = 0, owned = 0;
  allUnits.forEach(u => {
    ready += u.battle_ready;
    built += u.built;
    owned += u.owned;
    total += (u.battle_ready + u.built + u.owned);
  });
  document.getElementById("stat-total").textContent = total;
  document.getElementById("stat-ready").textContent = ready;
  document.getElementById("stat-ready-of").textContent = ready;
  document.getElementById("stat-built").textContent = built;
  document.getElementById("stat-owned").textContent = owned;
  // Everything that isn't battle ready yet: built but unpainted, or on the sprue.
  const opportunity = built + owned;
  document.getElementById("stat-opportunity").textContent = opportunity;

  // Ring: battle ready / built / sprue as one circle, battle-ready share in the middle.
  const pct = total ? Math.round(ready / total * 100) : 0;
  const r = total ? ready / total * 100 : 0;
  const b = total ? (ready + built) / total * 100 : 0;
  document.getElementById("paint-pct").textContent = `${pct}%`;
  document.getElementById("paint-ring").style.background = total
    ? `conic-gradient(var(--ready) 0 ${r}%, var(--built) ${r}% ${b}%, var(--owned) ${b}% 100%)`
    : "conic-gradient(var(--border) 0 100%)";
  document.getElementById("opportunity-note").textContent = !opportunity
    ? "All caught up. Time to shop?"
    : opportunity < 10 ? "A few evenings of fun" : opportunity < 50 ? "Plenty of weekends ahead" : "Projects for years to come";
}

// Battle ready / built / sprue as one bar per unit.
function progressHtml(u) {
  const total = u.battle_ready + u.built + u.owned;
  if (!total) return "";
  const pct = n => (n / total * 100).toFixed(1);
  const done = u.battle_ready === total;
  return `
    <div class="unit-progress${done ? " done" : ""}" title="${u.battle_ready} battle ready, ${u.built} built, ${u.owned} on the sprue">
      <div class="bar">
        <i style="width:${pct(u.battle_ready)}%; background:var(--ready)"></i><i style="width:${pct(u.built)}%; background:var(--built)"></i><i style="width:${pct(u.owned)}%; background:var(--owned)"></i>
      </div>
      <span>${done ? "✓ all battle ready" : `${u.battle_ready}/${total} battle ready`}</span>
    </div>`;
}

// Saves run one after another so a fast series of clicks reaches the server in order.
let saveQueue = Promise.resolve();

function saveUnit(u) {
  const payload = JSON.stringify({
    faction_id: currentFaction,
    unit_id: u.unit_id,
    unit_name: u.name,
    battle_ready: u.battle_ready,
    built: u.built,
    owned: u.owned,
    builds: u.builds || [],
    notes: u.notes,
    core: Boolean(u.core),
    banned: Boolean(u.banned)
  });
  const statusEl = document.getElementById("save-status");
  statusEl.textContent = "Saving...";
  statusEl.style.color = "#f59e0b";
  updateStats();

  saveQueue = saveQueue.then(async () => {
    try {
      const res = await fetch("/api/inventory/update", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: payload
      });
      if (!res.ok) {
        const detail = (await readJson(res)).detail;
        throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
      }
      statusEl.textContent = "✓ Saved to inventory.json";
      statusEl.style.color = "#10b981";
      await populateFactionDropdowns(true);
    } catch (err) {
      statusEl.textContent = "✗ Save failed: " + (err.message || err);
      statusEl.style.color = "#f87171";
    }
  });
  return saveQueue;
}

// --- Build groups: how the built models of a unit are equipped --------------
// e.g. [{count: 1, magnetized: true, weapons: []}, {count: 2, magnetized: false, weapons: ["Gauss destructor"]}]

function buildsHtml(u) {
  const recorded = u.builds.reduce((n, g) => n + (g.count || 0), 0);
  const builtModels = u.battle_ready + u.built;
  const rows = u.builds.map((g, i) => {
    const pills = g.magnetized
      ? `<span class="mag-badge">🧲 any loadout</span>`
      : u.weapon_names.map(w =>
          `<span class="gear-pill ${g.weapons.includes(w) ? "selected" : ""}" data-weapon="${esc(w)}">${esc(w)}</span>`
        ).join("");
    return `
      <div class="build-row" data-index="${i}">
        <input type="number" class="build-count" min="1" value="${esc(g.count)}" title="Number of models built like this">
        <span class="build-x">×</span>
        <label class="mag"><input type="checkbox" class="build-mag" ${g.magnetized ? "checked" : ""}> Magnetized</label>
        <div class="wargear-pills">${pills}</div>
        <button class="build-del" title="Remove this build">✕</button>
      </div>`;
  }).join("");
  const hint = recorded > builtModels
    ? `<span class="build-warn">⚠ ${recorded} models in builds, but only ${builtModels} built</span>`
    : (builtModels > recorded ? `<span class="build-hint">${builtModels - recorded} built model(s) without a recorded loadout</span>` : "");
  return `
    <div class="builds">
      <div class="builds-head">
        <span>Loadouts of built models</span>
        <button class="build-add">+ Add build</button>
        ${hint}
      </div>
      ${rows}
    </div>`;
}

function bindBuildEditor(card, u) {
  const changed = () => { saveUnit(u); render(); };
  const add = card.querySelector(".build-add");
  if (add) {
    add.addEventListener("click", () => {
      const recorded = u.builds.reduce((n, g) => n + g.count, 0);
      const count = Math.max(1, u.battle_ready + u.built - recorded);
      u.builds.push({ count, magnetized: false, weapons: [] });
      render();  // not saved until it has weapons or is magnetized
    });
  }
  card.querySelectorAll(".build-row").forEach(row => {
    const g = u.builds[parseInt(row.dataset.index, 10)];
    row.querySelector(".build-count").addEventListener("change", e => {
      g.count = Math.max(1, parseInt(e.target.value, 10) || 1);
      changed();
    });
    row.querySelector(".build-mag").addEventListener("change", e => {
      g.magnetized = e.target.checked;
      if (g.magnetized) g.weapons = [];
      changed();
    });
    row.querySelector(".build-del").addEventListener("click", () => {
      u.builds.splice(parseInt(row.dataset.index, 10), 1);
      changed();
    });
    row.querySelectorAll(".gear-pill").forEach(pill => {
      pill.addEventListener("click", () => {
        const w = pill.dataset.weapon;
        g.weapons = g.weapons.includes(w) ? g.weapons.filter(x => x !== w) : [...g.weapons, w];
        saveUnit(u);
        pill.classList.toggle("selected");
      });
    });
  });
}

// Unit rows whose "Loadouts & notes" are open survive a re-render.
const openDetails = new Set();

// "1 models = 80 pts, 2 models = 155 pts" -> "80 pts" / "from 65 pts"
function shortPoints(points) {
  const all = [...String(points || "").matchAll(/= (\d+) pts/g)].map(m => Number(m[1]));
  if (!all.length) return points || "";
  const low = Math.min(...all);
  return all.length > 1 ? `from ${low} pts` : `${low} pts`;
}

function detailsSummary(u, wargearHtml) {
  const parts = [wargearHtml ? "Loadouts & notes" : "Notes"];
  if (u.builds && u.builds.length) parts.push(`${u.builds.length} build${u.builds.length === 1 ? "" : "s"}`);
  if (u.notes) parts.push("📝");
  return parts.join(" · ");
}

function render() {
  updateStats();
  const q = document.getElementById("search-input").value.toLowerCase();
  const container = document.getElementById("units-list");
  container.innerHTML = "";

  const filtered = allUnits.filter(u => {
    const matchesQuery = u.name.toLowerCase().includes(q) || (u.keywords && u.keywords.toLowerCase().includes(q));
    const hasModels = (u.battle_ready + u.built + u.owned) > 0 || u.core || u.banned;
    return matchesQuery && (!onlyOwned || hasModels);
  });

  // 40k: the GW app's order (characters, battleline, ...). Other games: the
  // player's own sections, in the order they first appear. Alphabetical within.
  const gameArmy = isGameArmy(currentFaction);
  if (gameArmy) container.appendChild(addOwnUnitButton());
  const ownOrder = [...new Set(allUnits.map(u => u.section || "Units"))];
  const sectionKey = u => gameArmy ? (u.section || "Units") : sectionOf(u.keywords);
  const sectionTitle = key => gameArmy ? esc(key) : APP_SECTION_TITLES[key];
  const sectionIdx = u => gameArmy ? ownOrder.indexOf(sectionKey(u)) : APP_SECTIONS.indexOf(sectionKey(u));
  filtered.sort((a, b) => sectionIdx(a) - sectionIdx(b) || byAppName(a.name, b.name));
  const sectionCounts = {};
  filtered.forEach(u => { const k = sectionKey(u); sectionCounts[k] = (sectionCounts[k] || 0) + 1; });
  let lastSection = null;
  if (gameArmy && !allUnits.length) {
    container.insertAdjacentHTML("beforeend", `<p class="data-note own-units-hint">This army's game has no rules data
      in the app, so its units are yours to list: add each unit you own (or want), with a section like
      <em>HQ</em> or <em>Troops</em> and its points if you like.</p>`);
  }

  filtered.forEach(u => {
    u.builds = u.builds || [];
    const wargearHtml = (u.weapon_names && u.weapon_names.length > 0) ? buildsHtml(u) : "";
    const section = sectionKey(u);
    if (section !== lastSection) {
      const heading = document.createElement("h3");
      heading.className = "roster-section inventory-section";
      heading.innerHTML = `${sectionTitle(section)} <small>${sectionCounts[section]}</small>`;
      container.appendChild(heading);
      lastSection = section;
    }

    const card = document.createElement("div");
    card.className = "unit-card";
    card.innerHTML = `
      <div class="unit-info">
        <div class="unit-name"><button class="core-star${u.core ? " on" : ""}" title="Core list: the list builder includes starred units whenever it can" aria-pressed="${u.core ? "true" : "false"}">${u.core ? "★" : "☆"}</button>${u.own_unit ? "" : `<button class="ban-btn${u.banned ? " on" : ""}" title="Ban: never offered to the AI for this army" aria-pressed="${u.banned ? "true" : "false"}">🚫</button>`}<span class="unit-title">${esc(u.name)}</span>${u.own_unit ? ` <button class="copy-btn own-unit-edit" data-edit-unit="${esc(u.unit_id)}" title="Change name, section or points" aria-label="Edit ${esc(u.name)}">✏️</button>` : ""}${u.restricted_to ? ` <span class="badge" title="The rules only allow this unit in a ${esc(u.restricted_to)} army; the list builder skips it.">${esc(u.restricted_to)} only</span>` : ""}</div>
        <div class="unit-meta" title="${esc(u.points)}&#10;${esc(u.keywords || "")}">
          <span class="unit-pts">${esc(shortPoints(u.points))}</span>
          <span class="unit-kw">${esc(u.keywords || "")}</span>
        </div>
        <div class="progress-slot">${progressHtml(u)}</div>
        <details class="unit-details" ${openDetails.has(u.unit_id) ? "open" : ""}>
          <summary>${esc(detailsSummary(u, wargearHtml))}</summary>
          ${wargearHtml}
          <div class="extra">
            <input type="text" placeholder="Notes (e.g. paint scheme, proxy)..." value="${esc(u.notes)}">
          </div>
        </details>
      </div>
      <div class="counters">
        <div class="counter-group">
          <span class="counter-label lbl-ready">Battle Ready</span>
          <div class="btn-row">
            <button class="step-btn" data-field="battle_ready" data-delta="-1">-</button>
            <span class="count-val" data-field="battle_ready">${u.battle_ready}</span>
            <button class="step-btn" data-field="battle_ready" data-delta="1" title="One more painted model (taken from Built, else from the sprue)">+</button>
          </div>
        </div>
        <div class="counter-group">
          <span class="counter-label lbl-built">Built</span>
          <div class="btn-row">
            <button class="step-btn" data-field="built" data-delta="-1">-</button>
            <span class="count-val" data-field="built">${u.built}</span>
            <button class="step-btn" data-field="built" data-delta="1" title="One more built model (taken from the sprue if there is one)">+</button>
          </div>
        </div>
        <div class="counter-group">
          <span class="counter-label lbl-owned">On Sprue</span>
          <div class="btn-row">
            <button class="step-btn" data-field="owned" data-delta="-1">-</button>
            <span class="count-val" data-field="owned">${u.owned}</span>
            <button class="step-btn" data-field="owned" data-delta="1">+</button>
          </div>
        </div>
      </div>
    `;

    const details = card.querySelector(".unit-details");
    details.addEventListener("toggle", () => {
      if (details.open) openDetails.add(u.unit_id); else openDetails.delete(u.unit_id);
    });

    const star = card.querySelector(".core-star");
    const banBtn = card.querySelector(".ban-btn");
    // ★ and 🚫 exclude each other: wanting a unit and never wanting it.
    const showMarks = () => {
      star.classList.toggle("on", !!u.core);
      star.textContent = u.core ? "★" : "☆";
      star.setAttribute("aria-pressed", u.core ? "true" : "false");
      if (banBtn) {   // not on units of other games (no AI there)
        banBtn.classList.toggle("on", !!u.banned);
        banBtn.setAttribute("aria-pressed", u.banned ? "true" : "false");
      }
      card.classList.toggle("banned", !!u.banned);
    };
    star.addEventListener("click", () => {
      u.core = !u.core;
      if (u.core) u.banned = false;
      showMarks();
      saveUnit(u);
    });
    if (banBtn) banBtn.addEventListener("click", () => {
      u.banned = !u.banned;
      if (u.banned) u.core = false;
      showMarks();
      saveUnit(u);
    });
    card.classList.toggle("banned", !!u.banned);

    card.querySelectorAll("button[data-field]").forEach(btn => {
      btn.addEventListener("click", () => {
        stepCount(u, btn.dataset.field, parseInt(btn.dataset.delta, 10));
        card.querySelectorAll(".count-val[data-field]").forEach(el => { el.textContent = u[el.dataset.field]; });
        card.querySelector(".progress-slot").innerHTML = progressHtml(u);
        saveUnit(u);
      });
    });

    bindBuildEditor(card, u);

    const noteInput = card.querySelector(".extra input[type='text']");
    noteInput.addEventListener("change", () => { u.notes = noteInput.value; saveUnit(u); });

    container.appendChild(card);
  });
}

function detachmentLabel(r) {
  const dets = (r.detachments || []).map(d => `${d.name} (${d.detachment_points} DP)`).join(" + ");
  return dets || "No detachment";
}

// Where a unit comes from in the collection (computed by the app, per copy).
const STOCK_BADGES = {
  painted: '<span class="badge badge-stock" title="Painted / battle ready in your collection">PAINTED</span>',
  built: '<span class="badge badge-stock" title="Built but not painted yet">BUILT</span>',
  sprue: '<span class="badge badge-stock" title="Owned but still on the sprue">ON SPRUE</span>',
  partial: '<span class="badge badge-buy" title="Some models are in your collection, the rest still to buy">PARTLY OWNED</span>',
  buy: '<span class="badge badge-buy" title="Not in your collection">TO BUY</span>',
};

let lastGenerateParams = null;
