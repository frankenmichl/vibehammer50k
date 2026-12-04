// Army setup (battle size, detachments, Force Disposition), army dropdowns, server config, init().
// Part of the app's script, split into files that load in order (see index.html);
// top-level code may only use what an earlier file (or this one) defines.

// --- Army setup: battle size -> detachments -> Force Disposition -------------
// Nothing picked means the model chooses (guided by the meta briefing).
let setup = { factionId: "", sizes: [], detachments: [], presets: [] };
let chosenDetachments = [];
let chosenDisposition = null;

// "purge-the-foe" -> "Purge the Foe"
function prettyBattleSize(id) {
  return { incursion: "Incursion", "strike-force": "Strike Force", onslaught: "Onslaught",
           "combat-patrol": "Combat Patrol" }[id] || id || "";
}

function prettyDisposition(id) {
  const small = new Set(["the", "of", "and", "a", "to"]);
  return id.split("-").map((w, i) => (i && small.has(w)) ? w : w.charAt(0).toUpperCase() + w.slice(1)).join(" ");
}

function pointsLimit() {
  return parseInt(document.getElementById("points-limit").value, 10) || 2000;
}

function currentSize() {
  // Same rule as the server: up to 1000 pts is Incursion.
  const id = pointsLimit() <= 1000 ? "incursion" : "strike-force";
  return setup.sizes.find(s => s.id === id) || { id, name: id, dp: id === "incursion" ? 2 : 3, enhancements: id === "incursion" ? 2 : 4 };
}

function dpOf(names) {
  return names.reduce((sum, n) => sum + ((setup.detachments.find(d => d.name === n) || {}).dp || 0), 0);
}

function saveSetupChoice() {
  const settings = loadSettings();
  settings["setup-" + setup.factionId] = { detachments: chosenDetachments, disposition: chosenDisposition };
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  } catch {
    // storage unavailable: just don't remember
  }
}

async function loadArmySetup(factionId) {
  try {
    const res = await fetch("/api/detachments/" + encodeURIComponent(factionId));
    if (!res.ok) return;
    const data = await res.json();
    setup = { factionId, sizes: data.battle_sizes, detachments: data.detachments, presets: data.presets };
  } catch {
    return;
  }
  const saved = loadSettings()["setup-" + factionId] || {};
  chosenDetachments = (saved.detachments || []).filter(n => setup.detachments.some(d => d.name === n));
  chosenDisposition = saved.disposition || null;
  renderArmySetup();
}

function chip(label, { active = false, disabled = false, title = "", data = "" } = {}) {
  return `<button type="button" class="chip${active ? " active" : ""}" ${disabled ? "disabled" : ""}
    title="${esc(title)}" ${data}>${label}</button>`;
}

function renderArmySetup() {
  const size = currentSize();
  // A smaller battle size can make the chosen detachments too expensive.
  if (dpOf(chosenDetachments) > size.dp) {
    chosenDetachments = [];
    chosenDisposition = null;
  }
  const dpUsed = dpOf(chosenDetachments);

  // 1. Battle size
  document.getElementById("size-chips").innerHTML = setup.sizes.map(s =>
    chip(`${esc(s.name)} <small>${s.points}</small>`, { active: s.id === size.id && pointsLimit() === s.points, data: `data-points="${s.points}"` })
  ).join("");
  document.getElementById("size-hint").textContent = `${size.name}: ${size.dp} DP for detachments, up to ${size.enhancements} enhancements`;

  // 2. Detachments: meta line-ups as presets, then every detachment
  document.getElementById("dp-left").textContent = chosenDetachments.length
    ? `${dpUsed} of ${size.dp} DP` : "— the AI chooses";
  const same = names => names.length === chosenDetachments.length && names.every(n => chosenDetachments.includes(n));
  document.getElementById("preset-chips").innerHTML =
    chip("🤖 Let the AI choose", { active: !chosenDetachments.length, data: 'data-preset="ai"' })
    + setup.presets.filter(p => p.dp <= size.dp).map(p =>
      chip(`<span class="badge badge-meta">META #${p.rank}</span> ${esc(p.detachments.join(" + "))}`,
        { active: same(p.detachments), title: `${p.dp} DP`, data: `data-preset="${esc(JSON.stringify(p.detachments))}"` })
    ).join("");
  document.getElementById("detachment-chips").innerHTML = setup.detachments.map(d => {
    const on = chosenDetachments.includes(d.name);
    return chip(`${esc(d.name)} <small>${d.dp} DP</small>`, {
      active: on,
      disabled: !on && dpUsed + d.dp > size.dp,
      title: `Force Dispositions: ${d.dispositions.map(prettyDisposition).join(", ") || "none"}`,
      data: `data-detachment="${esc(d.name)}"`,
    });
  }).join("");

  // 3. Force Disposition: any one offered by a chosen detachment
  const offered = [...new Set(chosenDetachments.flatMap(n => (setup.detachments.find(d => d.name === n) || {}).dispositions || []))];
  if (chosenDisposition && !offered.includes(chosenDisposition)) chosenDisposition = null;
  document.getElementById("disposition-chips").innerHTML = offered.length
    ? chip("Any", { active: !chosenDisposition, data: 'data-disposition=""' })
      + offered.map(fd => chip(esc(prettyDisposition(fd)), { active: chosenDisposition === fd, data: `data-disposition="${esc(fd)}"` })).join("")
    : `<small class="setup-note">Pick detachments to choose one, or let the AI decide.</small>`;
}

document.querySelector(".army-setup").addEventListener("click", e => {
  const btn = e.target.closest("button.chip");
  if (!btn || btn.disabled) return;
  if (btn.dataset.points) {
    document.getElementById("points-limit").value = btn.dataset.points;
    rememberField("points-limit");
  } else if (btn.dataset.preset !== undefined) {
    chosenDetachments = btn.dataset.preset === "ai" ? [] : JSON.parse(btn.dataset.preset);
    chosenDisposition = null;
  } else if (btn.dataset.detachment) {
    const name = btn.dataset.detachment;
    chosenDetachments = chosenDetachments.includes(name)
      ? chosenDetachments.filter(n => n !== name) : [...chosenDetachments, name];
  } else if (btn.dataset.disposition !== undefined) {
    chosenDisposition = btn.dataset.disposition || null;
  }
  saveSetupChoice();
  renderArmySetup();
});

document.getElementById("points-limit").addEventListener("input", renderArmySetup);

let allFactions = [];

// "★ Necrons (14 models)", "   ↳ Blood Angels", "   ↳ Flesh Tearers (Blood Angels) · 3 models"
function factionLabel(f) {
  const name = (f.name || f.id) + (f.game ? ` (${f.game})` : f.custom ? ` (${f.base_name})` : "");
  if (f.parent) {
    return "\u00a0\u00a0\u00a0↳ " + name + (f.has_models ? ` · ${f.total_models} models` : "");
  }
  return f.has_models ? `★ ${name} (${f.total_models} models)` : name;
}

async function populateFactionDropdowns(keepSelection = false) {
  const res = await fetch("/api/factions");
  const factions = await res.json();
  factions.forEach(f => { factionParent[f.id] = f.parent; });
  allFactions = factions;

  const ownSelects = [
    document.getElementById("faction-select"),
    document.getElementById("builder-faction"),
    document.getElementById("lists-faction")
  ];

  ownSelects.forEach(sel => {
    const prevVal = sel.value;
    sel.innerHTML = "";
    // Armies of other games: inventory and lists (from their game pack), not the AI builder.
    factions.filter(f => !f.game || sel.id === "faction-select"
                         || (sel.id === "lists-faction" && appSettings.other_games)).forEach(f => {
      const opt = document.createElement("option");
      opt.value = f.id;
      opt.textContent = factionLabel(f);
      sel.appendChild(opt);
    });
    if (keepSelection && prevVal) {
      sel.value = prevVal;
    }
  });

  if (!keepSelection) {
    const oppSel = document.getElementById("opponent-faction");
    oppSel.innerHTML = "";
    // Your own armies aren't opponents.
    [...factions].filter(f => !f.custom)
      .sort((a, b) => (a.name || a.id).localeCompare(b.name || b.id))
      .forEach(f => {
        const opt = document.createElement("option");
        opt.value = f.id;
        opt.textContent = f.name || f.id;
        oppSel.appendChild(opt);
      });
  }
}

// Defaults from the server's environment (OLLAMA_URL, OPENAI_BASE_URL, ...).
// With VIBEHAMMER_LOCK_LLM_URLS the server decides where the AI runs.
async function applyServerConfig() {
  let cfg;
  try {
    cfg = await (await fetch("/api/config")).json();
  } catch {
    return;
  }
  const urls = { "ollama-url": cfg.ollama_url, "openai-url": cfg.openai_url };
  Object.entries(urls).forEach(([id, url]) => {
    const el = document.getElementById(id);
    if (url) el.value = url;
    if (cfg.llm_urls_locked) {
      el.readOnly = true;
      el.title = "Set by the server (VIBEHAMMER_LOCK_LLM_URLS)";
      el.dataset.locked = "1";
    }
  });
  serverConfig = cfg;
}

let serverConfig = {};

// The model the server suggests for the chosen provider (OLLAMA_MODEL, CLAUDE_MODEL).
function serverDefaultModel() {
  return currentProvider() === "anthropic" ? serverConfig.claude_model : currentProvider() === "ollama"
    ? serverConfig.ollama_model : "";
}

async function init() {
  await applyServerConfig();
  await loadAppSettings();
  ["llm-provider", "ollama-think", "inventory-mode", "opponent-notes", "points-limit", "use-player-rules"].forEach(restoreField);
  // Remembered server URLs only where the server allows choosing them.
  ["ollama-url", "openai-url"].forEach(id => { if (!document.getElementById(id).dataset.locked) restoreField(id); });
  await populateFactionDropdowns(false);
  ["faction-select", "builder-faction", "opponent-faction", "lists-faction"].forEach(restoreField);
  const sel = document.getElementById("faction-select");
  if (sel.options.length > 0) {
    currentFaction = sel.value;
    await loadUnits(currentFaction);
    updateArmyButtons();
    loadOverview();
    await loadMetaForBuilderFaction(document.getElementById("builder-faction").value);
  }
  loadModels();
}

async function loadUnits(factionId) {
  currentFaction = factionId;
  const res = await fetch("/api/units/" + encodeURIComponent(factionId));
  allUnits = await res.json();
  render();
  loadNotebook(factionId);
}
