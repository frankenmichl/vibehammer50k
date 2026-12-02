let currentFaction = "";
let allUnits = [];
let onlyOwned = false;
let lastGeneratedRoster = null;

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

async function readJson(res) {
  try {
    return await res.json();
  } catch {
    return { detail: `${res.status} ${res.statusText}` };
  }
}

document.querySelectorAll(".tab-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach(p => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(btn.dataset.tab).classList.add("active");
  });
});

// --- Remembered settings (per browser) ---------------------------------------
// Form fields whose last value is restored on the next visit.
const REMEMBERED_FIELDS = [
  "faction-select", "llm-provider", "ollama-url", "openai-url", "ollama-think", "builder-faction",
  "inventory-mode", "opponent-faction", "opponent-notes", "points-limit"
];
const SETTINGS_KEY = "vibehammer.settings";

function loadSettings() {
  try {
    return JSON.parse(localStorage.getItem(SETTINGS_KEY)) || {};
  } catch {
    return {};
  }
}

function rememberField(id) {
  const settings = loadSettings();
  const el = document.getElementById(id);
  settings[id] = el.type === "checkbox" ? el.checked : el.value;
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  } catch {
    // storage unavailable (e.g. private mode): just don't remember
  }
}

// Selects the remembered value if the list offers it; returns whether it did.
function restoreField(id) {
  const value = loadSettings()[id];
  const el = document.getElementById(id);
  if (value === undefined || value === null) return false;
  if (el.type === "checkbox") {
    el.checked = Boolean(value);
    return true;
  }
  if (el.tagName === "SELECT" && ![...el.options].some(o => o.value === value)) return false;
  el.value = value;
  return true;
}

REMEMBERED_FIELDS.forEach(id => {
  document.getElementById(id).addEventListener("change", () => rememberField(id));
});

// --- AI provider & model -------------------------------------------------------
const PROVIDERS = {
  ollama: {
    urlField: "ollama-url", urlLabel: "Ollama Server URL",
    think: "Let the model think first (very slow; qwen3.6 often answers with nothing afterwards)",
  },
  anthropic: {
    urlField: null,
    think: "Think harder (higher effort: better lists, slower and more expensive)",
    hint: "Uses ANTHROPIC_API_KEY from the server's environment.",
  },
  openai: {
    urlField: "openai-url", urlLabel: "API Base URL (OpenAI, OpenRouter, llama.cpp, LM Studio, ...)",
    think: "Think first (ignored by OpenAI-compatible servers)",
    hint: "Sends OPENAI_API_KEY from the server's environment, if set.",
  },
};

function currentProvider() {
  return document.getElementById("llm-provider").value;
}

function currentLlmUrl() {
  const field = PROVIDERS[currentProvider()].urlField;
  return field ? document.getElementById(field).value : "";
}

// The chosen model is remembered per provider.
function modelSettingKey() {
  return "model-" + currentProvider();
}

function applyProviderUi() {
  const p = PROVIDERS[currentProvider()];
  document.getElementById("llm-url-group").hidden = !p.urlField;
  ["ollama-url", "openai-url"].forEach(id => { document.getElementById(id).hidden = id !== p.urlField; });
  if (p.urlLabel) document.getElementById("llm-url-label").textContent = p.urlLabel;
  document.getElementById("llm-think-label").textContent = p.think;
  document.getElementById("llm-hint").textContent = p.hint || "";
}

async function loadModels() {
  applyProviderUi();
  const sel = document.getElementById("ollama-model");
  const settings = loadSettings();
  // "ollama-model" is where older versions stored the Ollama choice.
  const wanted = settings[modelSettingKey()] || (currentProvider() === "ollama" ? settings["ollama-model"] : null);
  const hint = document.getElementById("llm-hint");
  let models = [];
  try {
    const res = await fetch("/api/llm/models?provider=" + encodeURIComponent(currentProvider()) +
      "&url=" + encodeURIComponent(currentLlmUrl()));
    const data = await res.json();
    models = Array.isArray(data) ? data : (data.models || []);
    if (!Array.isArray(data)) {
      console.warn("Could not fetch models:", data.error);
      hint.textContent = "⚠ " + (data.error || "Could not fetch models");
    }
  } catch (e) {
    console.warn("Could not fetch models:", e);
  }
  if (models.length === 0) return;
  sel.innerHTML = "";
  models.forEach(m => {
    const opt = document.createElement("option");
    opt.value = m;
    opt.textContent = m;
    sel.appendChild(opt);
  });
  if (wanted && models.includes(wanted)) sel.value = wanted;
}

document.getElementById("ollama-model").addEventListener("change", e => {
  const settings = loadSettings();
  settings[modelSettingKey()] = e.target.value;
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  } catch {
    // storage unavailable: just don't remember
  }
});

async function loadMetaForBuilderFaction(factionId) {
  if (!factionId) return;
  const res = await fetch("/api/meta/" + encodeURIComponent(factionId));
  const meta = await res.json();
  document.getElementById("meta-detachments").value = (meta.preferred_detachments || []).join("\n");
  document.getElementById("meta-combos").value = (meta.core_combos || []).join("\n");
  document.getElementById("meta-avoid").value = (meta.avoid_units || []).join("\n");
}

async function populateFactionDropdowns(keepSelection = false) {
  const res = await fetch("/api/factions");
  const factions = await res.json();

  const ownSelects = [
    document.getElementById("faction-select"),
    document.getElementById("builder-faction")
  ];

  ownSelects.forEach(sel => {
    const prevVal = sel.value;
    sel.innerHTML = "";
    factions.forEach(f => {
      const opt = document.createElement("option");
      opt.value = f.id;
      opt.textContent = f.has_models
        ? "★ " + (f.name || f.id) + " (" + f.total_models + " models)"
        : (f.name || f.id);
      sel.appendChild(opt);
    });
    if (keepSelection && prevVal) {
      sel.value = prevVal;
    }
  });

  if (!keepSelection) {
    const oppSel = document.getElementById("opponent-faction");
    oppSel.innerHTML = "";
    [...factions]
      .sort((a, b) => (a.name || a.id).localeCompare(b.name || b.id))
      .forEach(f => {
        const opt = document.createElement("option");
        opt.value = f.id;
        opt.textContent = f.name || f.id;
        oppSel.appendChild(opt);
      });
  }
}

async function init() {
  ["llm-provider", "ollama-url", "openai-url", "ollama-think", "inventory-mode", "opponent-notes", "points-limit"].forEach(restoreField);
  await populateFactionDropdowns(false);
  ["faction-select", "builder-faction", "opponent-faction"].forEach(restoreField);
  const sel = document.getElementById("faction-select");
  if (sel.options.length > 0) {
    currentFaction = sel.value;
    await loadUnits(currentFaction);
    await loadMetaForBuilderFaction(document.getElementById("builder-faction").value);
  }
  loadModels();
}

async function loadUnits(factionId) {
  currentFaction = factionId;
  const res = await fetch("/api/units/" + encodeURIComponent(factionId));
  allUnits = await res.json();
  render();
}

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
    core: Boolean(u.core)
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

function render() {
  updateStats();
  const q = document.getElementById("search-input").value.toLowerCase();
  const container = document.getElementById("units-list");
  container.innerHTML = "";

  const filtered = allUnits.filter(u => {
    const matchesQuery = u.name.toLowerCase().includes(q) || (u.keywords && u.keywords.toLowerCase().includes(q));
    const hasModels = (u.battle_ready + u.built + u.owned) > 0 || u.core;
    return matchesQuery && (!onlyOwned || hasModels);
  });

  filtered.forEach(u => {
    u.builds = u.builds || [];
    const wargearHtml = (u.weapon_names && u.weapon_names.length > 0) ? buildsHtml(u) : "";

    const card = document.createElement("div");
    card.className = "unit-card";
    card.innerHTML = `
      <div class="unit-info">
        <div class="unit-name"><button class="core-star${u.core ? " on" : ""}" title="Core list: the list builder includes starred units whenever it can" aria-pressed="${u.core ? "true" : "false"}">${u.core ? "★" : "☆"}</button>${esc(u.name)}${u.restricted_to ? ` <span class="badge" title="The rules only allow this unit in a ${esc(u.restricted_to)} army; the list builder skips it.">${esc(u.restricted_to)} only</span>` : ""}</div>
        <div class="unit-meta">Points: ${esc(u.points)} | ${esc(u.keywords || "No keywords")}</div>
        <div class="progress-slot">${progressHtml(u)}</div>
        ${wargearHtml}
        <div class="extra">
          <input type="text" placeholder="Notes (e.g. paint scheme, proxy)..." value="${esc(u.notes)}">
        </div>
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

    const star = card.querySelector(".core-star");
    star.addEventListener("click", () => {
      u.core = !u.core;
      star.classList.toggle("on", u.core);
      star.textContent = u.core ? "★" : "☆";
      star.setAttribute("aria-pressed", u.core ? "true" : "false");
      saveUnit(u);
    });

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

// --- Opponent's list from a New Recruit JSON export ---------------------------
document.getElementById("opponent-list-file").addEventListener("change", async e => {
  const file = e.target.files[0];
  const status = document.getElementById("opponent-list-status");
  if (!file) return;
  status.textContent = "Reading…";
  try {
    const res = await fetch("/api/import/newrecruit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: await file.text() })
    });
    const data = await readJson(res);
    if (!res.ok) {
      status.textContent = "⚠ " + (data.detail || res.statusText);
      return;
    }
    const opp = document.getElementById("opponent-faction");
    if (data.faction_id && [...opp.options].some(o => o.value === data.faction_id)) {
      opp.value = data.faction_id;
      rememberField("opponent-faction");
    }
    const notes = document.getElementById("opponent-notes");
    notes.value = "Opponent's list:\n" + data.summary;
    rememberField("opponent-notes");
    status.textContent = `✓ ${data.name || "List"}: ${data.faction_id}, ${data.units.length} units, ${data.points} pts`
      + (data.unresolved.length ? ` (not recognised: ${data.unresolved.join(", ")})` : "");
  } catch (err) {
    status.textContent = "⚠ " + err.message;
  } finally {
    e.target.value = "";  // allow loading the same file again
  }
});

// --- Live progress while a list is built ------------------------------------
// The server streams one JSON object per line; show what the model is doing so
// a slow model and a hung one can be told apart.
const SILENCE_WARNING_SECS = 60;

function describeProgress(e) {
  const n = e.of ? ` of ${e.of}` : "";
  switch (e.step) {
    case "start":
      return { log: `Prepared ${e.candidates} candidate units${e.core ? `, ${e.core} from your core ★` : ""}.` };
    case "asking":
      return { line: `Attempt ${e.attempt}${n} · waiting for the model…` };
    case "writing":
      return { line: `Attempt ${e.attempt}${n} · model writing… ${e.chars.toLocaleString()} characters`
        + (e.thinking ? ` (thinking: ${e.thinking.toLocaleString()})` : "") };
    case "invalid_json":
      return { log: `Attempt ${e.attempt}: answer was not valid JSON (${e.chars.toLocaleString()} characters) → asking again.` };
    case "checked":
      return { log: e.valid
        ? `Attempt ${e.attempt}: legal list, ${e.points} pts.`
        : `Attempt ${e.attempt}: ${e.error_count} problem${e.error_count === 1 ? "" : "s"} — ${e.errors[0] || ""}` };
    case "repaired":
      return { log: `Attempt ${e.attempt}: fixed by the app${e.added ? ` (topped up ${e.added} unit${e.added === 1 ? "" : "s"})` : ""} → ${e.points} pts.` };
    case "improve":
      return { log: `Legal, but: ${e.issues.join(" ")} → one improvement round.` };
    default:
      return {};
  }
}

async function readProgressStream(res, out) {
  out.innerHTML = `
    <div class="progress-box">
      <div id="progress-line">Starting…</div>
      <ul id="progress-log"></ul>
    </div>`;
  const lineEl = document.getElementById("progress-line");
  const logEl = document.getElementById("progress-log");
  const started = Date.now();
  let lastEvent = Date.now();
  let line = "Starting…";
  const tick = () => {
    const secs = Math.round((Date.now() - started) / 1000);
    const silent = Math.round((Date.now() - lastEvent) / 1000);
    lineEl.textContent = `${line} · ${secs} s`
      + (silent >= SILENCE_WARNING_SECS ? ` · ⚠ nothing from the model for ${silent} s (loading the model, or stuck?)` : "");
  };
  const timer = setInterval(tick, 1000);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let nl;
      while ((nl = buffer.indexOf("\n")) >= 0) {
        const text = buffer.slice(0, nl).trim();
        buffer = buffer.slice(nl + 1);
        if (!text) continue;
        const event = JSON.parse(text);
        lastEvent = Date.now();
        if (event.step === "result") return { result: event.result };
        if (event.step === "error") {
          return { error: typeof event.detail === "string" ? event.detail : JSON.stringify(event.detail) };
        }
        const shown = describeProgress(event);
        if (shown.line) line = shown.line;
        if (shown.log) {
          const li = document.createElement("li");
          li.textContent = shown.log;
          logEl.appendChild(li);
        }
        tick();
      }
    }
    return { error: "The connection closed before the list was finished." };
  } finally {
    clearInterval(timer);
  }
}

// A second, optional model call: why the finished list works and where it is weak.
async function explainRoster() {
  if (!lastGeneratedRoster || !lastGenerateParams) return;
  const btn = document.getElementById("explain-btn");
  const box = document.getElementById("explain-box");
  btn.disabled = true;
  btn.textContent = "⏳ Explaining...";
  box.innerHTML = `<p style="color:var(--muted); font-size:0.88rem;">Asking the model to review this list...</p>`;
  try {
    const res = await fetch("/api/explain", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...lastGenerateParams, roster: lastGeneratedRoster })
    });
    const data = await readJson(res);
    if (!res.ok) {
      box.innerHTML = `<div class="warn-box">Could not explain the list: ${esc(data.detail || res.statusText)}</div>`;
      return;
    }
    document.getElementById("explain-detachment").textContent = data.detachment || "";
    (data.units || []).forEach(e => {
      const el = document.querySelector(`.roster-item[data-index="${e.index}"] .unit-why`);
      if (el) el.textContent = "💬 " + e.why;
    });
    const list = (title, items) => items && items.length
      ? `<strong>${title}</strong><ul style="margin:4px 0 8px; padding-left:20px;">${items.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
    const body = list("👍 Strengths", data.strengths) + list("👎 Weaknesses", data.weaknesses)
      + (data.text ? `<p style="white-space:pre-wrap;">${esc(data.text)}</p>` : "");
    box.innerHTML = body ? `<div class="gap-box" style="font-size:0.9rem;">${body}</div>` : "";
  } catch (err) {
    box.innerHTML = `<div class="warn-box">Connection error: ${esc(err.message)}</div>`;
  } finally {
    btn.disabled = false;
    btn.textContent = "🧠 Explain";
  }
}

function copyRosterText() {
  if (!lastGeneratedRoster) return;
  const r = lastGeneratedRoster;
  const lines = [
    `Detachments: ${detachmentLabel(r)}`,
    `Points: ${r.total_points} / ${r.points_limit} (${r.battle_size})`,
    ""
  ];
  (r.units || []).forEach(u => {
    const wl = u.is_warlord ? " [WARLORD]" : "";
    const gear = u.loadout ? ` - ${u.loadout}` : "";
    const enh = u.enhancement ? ` + ${u.enhancement.name} (+${u.enhancement.points})` : "";
    const lead = u.attached_to_name ? ` (leading ${u.attached_to_name})` : "";
    const auto = u.auto ? " [auto]" : "";
    lines.push(`${u.models}x ${u.name}${wl}${enh}${lead}${gear} (${u.points} pts)${auto}`);
  });
  copyText(lines.join("\n")).then(ok => {
    if (ok) alert("Army list copied to clipboard!");
    else showCopyFallback(lines.join("\n"));
  });
}

// navigator.clipboard only exists on HTTPS or localhost; the app is usually
// served over plain HTTP on the LAN, so fall back to the old execCommand route.
async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // fall through to the legacy route
    }
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  // Off-screen but still selectable; 16px avoids iOS zooming in on focus.
  ta.style.cssText = "position:fixed; top:0; left:-9999px; font-size:16px;";
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  ta.setSelectionRange(0, text.length); // iOS Safari ignores select()
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  ta.remove();
  return ok;
}

// Last resort: show the text selected so it can be copied by hand.
function showCopyFallback(text) {
  const overlay = document.createElement("div");
  overlay.style.cssText = "position:fixed; inset:0; background:rgba(0,0,0,0.6); display:flex; align-items:center; justify-content:center; z-index:1000; padding:16px;";
  overlay.innerHTML = `
    <div class="panel-box" style="width:min(640px, 100%);">
      <p style="margin-top:0;">Copying is blocked here. The list is selected below: copy it with Ctrl+C / ⌘C or long-press → Copy.</p>
      <textarea readonly style="width:100%; height:50vh; font-size:16px; box-sizing:border-box;"></textarea>
      <button class="copy-btn" style="margin-top:8px;">Close</button>
    </div>`;
  const ta = overlay.querySelector("textarea");
  ta.value = text;
  overlay.querySelector("button").addEventListener("click", () => overlay.remove());
  overlay.addEventListener("click", e => { if (e.target === overlay) overlay.remove(); });
  document.body.appendChild(overlay);
  ta.focus();
  ta.select();
}

document.getElementById("save-meta-btn").addEventListener("click", async () => {
  const factionId = document.getElementById("builder-faction").value;
  const splitLines = id => document.getElementById(id).value.split("\n").map(s => s.trim()).filter(Boolean);
  const res = await fetch("/api/meta/" + encodeURIComponent(factionId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      preferred_detachments: splitLines("meta-detachments"),
      core_combos: splitLines("meta-combos"),
      avoid_units: splitLines("meta-avoid")
    })
  });
  const statusEl = document.getElementById("save-status");
  statusEl.textContent = res.ok ? "✓ Meta briefing saved" : "✗ Saving meta briefing failed";
  statusEl.style.color = res.ok ? "#10b981" : "#f87171";
});

document.getElementById("generate-btn").addEventListener("click", async () => {
  const btn = document.getElementById("generate-btn");
  const out = document.getElementById("roster-output");
  btn.disabled = true;
  btn.textContent = "⏳ Analyzing matchup & building roster...";
  out.innerHTML = `<div style="text-align:center; padding:50px; color:var(--muted);">Evaluating 11th-edition meta synergies, wargear & enhancements...</div>`;
  // Stacked layout (iPad portrait, phones): jump to where the progress shows up.
  if (window.matchMedia("(max-width: 850px)").matches) {
    out.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  try {
    lastGenerateParams = {
      provider: currentProvider(),
      ollama_url: currentLlmUrl(),
      think: document.getElementById("ollama-think").checked,
      model: document.getElementById("ollama-model").value,
      faction_id: document.getElementById("builder-faction").value,
      opponent_faction: document.getElementById("opponent-faction").value,
    };
    const res = await fetch("/api/generate/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        provider: currentProvider(),
        ollama_url: currentLlmUrl(),
        think: document.getElementById("ollama-think").checked,
        model: document.getElementById("ollama-model").value,
        faction_id: document.getElementById("builder-faction").value,
        opponent_faction: document.getElementById("opponent-faction").value,
        opponent_notes: document.getElementById("opponent-notes").value,
        points_limit: parseInt(document.getElementById("points-limit").value, 10),
        inventory_mode: document.getElementById("inventory-mode").value
      })
    });

    if (!res.ok || !res.body) {
      const err = await readJson(res);
      const detail = typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail);
      out.innerHTML = `<div class="warn-box"><strong>Error:</strong> ${esc(detail || "Unknown error")}</div>`;
      return;
    }
    const streamed = await readProgressStream(res, out);
    if (streamed.error) {
      out.innerHTML = `<div class="warn-box"><strong>Error:</strong> ${esc(streamed.error)}</div>`;
      return;
    }
    const data = streamed.result;

    lastGeneratedRoster = data;
    let html = `
      <div class="roster-header">
        <div>
          <h2 style="margin:0; font-size:1.2rem;">${esc(detachmentLabel(data))}${data.detachment_meta_rank ? ` <span class="badge badge-meta" title="Rank among the faction's proven detachments in the meta briefing">META #${esc(data.detachment_meta_rank)}</span>` : ""}</h2>
          <div id="explain-detachment" style="font-size:0.85rem; margin-top:4px;"></div>
          <div style="font-size:0.85rem; color:var(--muted); margin-top:4px;">
            Points: <strong style="color:${data.valid ? "#10b981" : "#f87171"};">${esc(data.total_points)} / ${esc(data.points_limit)}</strong>
            (${esc(data.battle_size)}${data.force_disposition ? ", " + esc(data.force_disposition) : ""}, attempts: ${esc(data.attempts)})
          </div>
        </div>
        <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:flex-start;">
          <button class="copy-btn" onclick="copyRosterText()">📋 Copy List</button>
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
      html += `<p style="font-size:0.88rem; color:var(--muted); margin:0 0 10px;"><strong>${esc(s.units)} units:</strong> ${esc(parts.join(", "))}.</p>`;
    }

    html += `<div id="explain-box"></div>`;

    if (data.strategy) {
      html += `<p style="background:#12141a; padding:12px; border-radius:8px; font-size:0.92rem; line-height:1.5; margin-top:0;"><strong>Tactical Gameplan:</strong> ${esc(data.strategy)}</p>`;
    }

    (data.units || []).forEach((u, i) => {
      const gearLine = u.loadout ? `<div style="font-size:0.82rem; color:#93c5fd; margin-top:2px;">⚔️ ${esc(u.loadout)}</div>` : "";
      const enhLine = u.enhancement ? `<div style="font-size:0.82rem; color:#c4b5fd; margin-top:2px;">✨ ${esc(u.enhancement.name)} (+${esc(u.enhancement.points)} pts)</div>` : "";
      const leadLine = u.attached_to_name ? `<div style="font-size:0.82rem; color:var(--muted); margin-top:2px;">↳ leading ${esc(u.attached_to_name)}</div>` : "";
      html += `
        <div class="roster-item" data-index="${i}">
          <div>
            <strong>${esc(u.models)}× ${esc(u.name)}</strong>
            ${u.is_warlord ? '<span class="badge badge-wl">WARLORD</span>' : ''}
            ${u.core ? '<span class="badge badge-core" title="Starred in your core list">★ CORE</span>' : ''}
            ${u.meta_rank ? `<span class="badge badge-meta" title="Rank among the faction's most-taken units in winning lists">META #${esc(u.meta_rank)}</span>` : ''}
            ${STOCK_BADGES[u.stock] || ''}
            ${u.auto ? `<span class="badge" title="${esc(u.auto)} by the app to reach the points window">AUTO</span>` : ''}
            ${gearLine}${enhLine}${leadLine}
            <div style="font-size:0.8rem; color:var(--muted); margin-top:2px;">${esc(u.role)}</div>
            <div class="unit-why"></div>
          </div>
          <div style="font-weight:700; color:#e5e7eb;">${esc(u.points)} pts</div>
        </div>
      `;
    });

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
  } catch (err) {
    out.innerHTML = `<div class="warn-box">Connection error: ${esc(err.message)}</div>`;
  } finally {
    btn.disabled = false;
    btn.textContent = "✨ Generate Optimal List";
  }
});

document.getElementById("faction-select").addEventListener("change", e => loadUnits(e.target.value));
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

init();
