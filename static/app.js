// Every request that changes data carries X-Vibehammer: 1; the server rejects
// ones without it, so other web pages can't send them through your browser.
const plainFetch = window.fetch.bind(window);
window.fetch = (url, options = {}) => {
  const method = (options.method || "GET").toUpperCase();
  if (method === "GET" || method === "HEAD") return plainFetch(url, options);
  return plainFetch(url, { ...options, headers: { ...(options.headers || {}), "X-Vibehammer": "1" } });
};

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

function activateTab(tabId, { showLists = true } = {}) {
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === tabId));
  document.querySelectorAll(".tab-panel").forEach(p => p.classList.toggle("active", p.id === tabId));
  if (tabId === "tab-data") {
    loadModels();          // e.g. a model installed meanwhile
    loadDataTab();
    loadRulesInfo();
    loadImportProblems();
  }
  if (tabId === "tab-overview") loadOverview();
  if (tabId === "tab-games") loadGames();
  if (tabId === "tab-builder") {
    // The rules may just have been edited in the inventory's notebook.
    loadPlayerRulesPreview(document.getElementById("builder-faction").value);
  }
  if (tabId === "tab-lists") {
    listOut = document.getElementById("lists-output");
    updateListsButtons();
    if (showLists && !editState) showSavedLists();
  }
}

document.querySelectorAll(".tab-btn").forEach(btn => {
  btn.addEventListener("click", () => activateTab(btn.dataset.tab));
});

// --- Data tab: backups ----------------------------------------------------------
function describeData(d) {
  const parts = [`${d.models} models in ${d.armies} ${d.armies === 1 ? "army" : "armies"}`];
  if (d.own_armies) parts.push(`${d.own_armies} own ${d.own_armies === 1 ? "army" : "armies"}`);
  if (d.notebooks) parts.push(`${d.notebooks} ${d.notebooks === 1 ? "notebook" : "notebooks"}`);
  if (d.lists) parts.push(`${d.lists} saved ${d.lists === 1 ? "list" : "lists"}`);
  return parts.join(", ");
}

async function loadDataTab() {
  try {
    const data = await (await fetch("/api/backups")).json();
    document.getElementById("backup-current").textContent = "Right now: " + describeData(data.current) + ".";
    document.getElementById("snapshots-kept").textContent = data.kept;
    const list = document.getElementById("snapshot-list");
    list.innerHTML = data.snapshots.length ? data.snapshots.map(s => `
      <div class="snapshot">
        <div>
          <strong>${{ meta: "📘 Meta briefing", lists: "📜 Saved lists" }[s.kind] || "📦 Collection"}</strong>
          <small>${esc(new Date(s.modified).toLocaleString())}${s.before_restore ? " · before a restore" : ""}${s.before_move ? " · before a move" : ""}</small>
        </div>
        <div class="snapshot-actions">
          <a class="copy-btn" href="/api/backups/${encodeURIComponent(s.name)}" download title="Download">⬇</a>
          <button class="copy-btn" data-restore="${esc(s.name)}">Restore</button>
        </div>
      </div>`).join("") : `<p class="data-note">None yet: the first one appears with the first change tomorrow.</p>`;
  } catch (err) {
    document.getElementById("backup-current").textContent = "⚠ " + err.message;
  }
}

// --- Data tab: rules data ------------------------------------------------------
let dataInfo = null;

async function loadRulesInfo() {
  try {
    dataInfo = await (await fetch("/api/data-info")).json();
  } catch {
    return;
  }
  const r = dataInfo.rules;
  const date = d => d ? new Date(d).toLocaleDateString() : "unknown";
  document.getElementById("rules-info").innerHTML = `
    <div>App version <code>${esc(dataInfo.app ? dataInfo.app.version : "unknown")}</code>.</div>
    <div>Rules package <code>${esc(r.package)} ${esc(r.version)}</code>, latest balance dataslate
      <strong>${esc(date(r.dataslate))}</strong>${r.provisional ? " (some entries still provisional)" : ""}.</div>
    <div>Rules database built ${esc(r.database_built ? new Date(r.database_built).toLocaleString() : "—")}.</div>
    ${dataInfo.meta.window ? `<div>Meta statistics: ${esc(dataInfo.meta.window)}.</div>` : ""}`;
  showMetaInfo();
  fillFeedbackLinks();
}

const UPDATE_STEPS = {
  container: `git pull
docker compose build --pull --no-cache
docker compose up -d`,
  source: `git pull
make update
# then restart the app (make run / make dev)`,
};

document.getElementById("check-update-btn").addEventListener("click", async () => {
  const status = document.getElementById("update-status");
  status.textContent = "Checking…";
  const res = await fetch("/api/data-info/latest");
  const data = await readJson(res);
  if (!res.ok) {
    status.textContent = "⚠ " + (data.detail || res.statusText);
    return;
  }
  if (!data.update_available) {
    status.textContent = `✓ Up to date (${data.current}).`;
    return;
  }
  const install = (dataInfo && dataInfo.install) || "source";
  status.innerHTML = `
    <div>✨ New rules data: <strong>${esc(data.latest)}</strong> (you have ${esc(data.current)}).
      Update the app ${install === "container" ? "container" : "installation"} on the server:</div>
    <pre class="update-steps">${esc(UPDATE_STEPS[install])}</pre>
    <div class="data-note">Your collection and notebooks are not touched; the rules database is rebuilt
      automatically${install === "container" ? " when the container starts" : ""}.</div>`;
});

// --- Data tab: import problems ------------------------------------------------------
async function loadImportProblems() {
  const box = document.getElementById("import-problems");
  let data;
  try {
    data = await (await fetch("/api/import-problems")).json();
  } catch {
    return;
  }
  if (!data.count) {
    box.innerHTML = `<p class="data-note">✓ Nothing logged: every shared list was understood.</p>`;
    return;
  }
  box.innerHTML = `
    <div class="snapshot-list">${data.entries.slice(0, 10).map(e => `
      <div class="snapshot"><div>
        <strong>${esc(e.problems.map(p => p.text).join(", "))}</strong>
        <small>${esc(new Date(e.time).toLocaleString())} · ${esc(e.language || "unknown language")}
          · ${esc([...new Set(e.problems.map(p => p.kind))].join(", "))}</small>
      </div></div>`).join("")}</div>
    <div class="data-buttons" style="margin-top:10px;">
      <a class="primary-btn" href="${esc(data.issue_url)}" target="_blank" rel="noopener">🐞 Report on GitHub</a>
      <a class="copy-btn" href="/api/import-problems/download" download>⬇ Download log</a>
      <button class="copy-btn" id="clear-import-problems">Clear</button>
    </div>
    <p class="data-note" style="margin-top:8px;">The report opens a pre-filled issue with the unknown terms;
      attach the downloaded log (it holds the list texts). ${data.count} logged.</p>`;
}

document.getElementById("import-problems").addEventListener("click", async e => {
  if (e.target.id !== "clear-import-problems") return;
  if (!confirm("Clear the import problem log?")) return;
  await fetch("/api/import-problems", { method: "DELETE" });
  loadImportProblems();
});

async function afterRestore(summary, label) {
  document.getElementById("restore-status").textContent =
    `✓ Restored ${label}` + (summary && summary.models !== undefined ? `: ${describeData(summary)}.` : ".")
    + " The state before is kept as a snapshot below.";
  await populateFactionDropdowns(true);
  await loadUnits(document.getElementById("faction-select").value);
  updateArmyButtons();
  loadDataTab();
}

document.getElementById("restore-file").addEventListener("change", async e => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  const status = document.getElementById("restore-status");
  let data;
  try {
    data = JSON.parse(await file.text());
  } catch {
    status.textContent = "⚠ That file is not a backup (not valid JSON).";
    return;
  }
  const created = data.created ? ` from ${new Date(data.created).toLocaleString()}` : "";
  if (!confirm(`Replace everything you entered with the backup${created}? The current state is kept as a snapshot.`)) return;
  const res = await fetch("/api/restore", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data)
  });
  const out = await readJson(res);
  if (!res.ok) {
    status.textContent = "⚠ " + (out.detail || res.statusText);
    return;
  }
  afterRestore(out.restored, `the backup${created}`);
});

document.getElementById("snapshot-list").addEventListener("click", async e => {
  const btn = e.target.closest("button[data-restore]");
  if (!btn) return;
  const name = btn.dataset.restore;
  if (!confirm(`Go back to this snapshot? The current state is kept as another snapshot.`)) return;
  const res = await fetch(`/api/backups/${encodeURIComponent(name)}/restore`, { method: "POST" });
  const out = await readJson(res);
  if (!res.ok) {
    document.getElementById("restore-status").textContent = "⚠ " + (out.detail || res.statusText);
    return;
  }
  afterRestore(out.restored, "the snapshot");
});

// --- Remembered settings (per browser) ---------------------------------------
// Form fields whose last value is restored on the next visit.
const REMEMBERED_FIELDS = [
  "faction-select", "llm-provider", "ollama-url", "openai-url", "ollama-think", "builder-faction", "lists-faction",
  "inventory-mode", "opponent-faction", "opponent-notes", "points-limit", "use-player-rules"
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
    hint: "OPENAI_API_KEY (set on the server) is only sent to the server's OPENAI_BASE_URL.",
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
  updateAiSummary();
}

async function loadModels() {
  applyProviderUi();
  const sel = document.getElementById("ollama-model");
  const settings = loadSettings();
  // "ollama-model" is where older versions stored the Ollama choice.
  const wanted = settings[modelSettingKey()] || (currentProvider() === "ollama" ? settings["ollama-model"] : null);
  const hint = document.getElementById("llm-hint");
  // What the AI server really has: for Ollama the installed models, with their
  // parameters and size. Nothing made up when it can't be reached.
  let models = [];
  hint.textContent = "";
  try {
    const res = await fetch("/api/llm/models?details=1&provider=" + encodeURIComponent(currentProvider()) +
      "&url=" + encodeURIComponent(currentLlmUrl()));
    const data = await res.json();
    models = Array.isArray(data) ? data : (data.models || []);
    if (!Array.isArray(data)) {
      console.warn("Could not fetch models:", data.error);
      hint.textContent = "⚠ " + (data.error || "Could not fetch models");
    }
  } catch (e) {
    console.warn("Could not fetch models:", e);
    hint.textContent = "⚠ The AI server can't be reached.";
  }
  models = models.map(m => typeof m === "string" ? { name: m } : m);
  sel.innerHTML = "";
  if (models.length === 0) {
    // Keep the remembered choice visible (and usable once the server is back).
    const fallback = wanted || serverDefaultModel();
    if (fallback) {
      const opt = new Option(`${fallback} (not reachable right now)`, fallback);
      sel.appendChild(opt);
    }
    updateAiSummary();
    return;
  }
  models.forEach(m => {
    const facts = [m.params, m.size_gb ? `${m.size_gb} GB` : "",
                   m.context ? `${Math.round(m.context / 1024)}k context (measured)` : ""].filter(Boolean).join(" · ");
    sel.appendChild(new Option(facts ? `${m.name} · ${facts}` : m.name, m.name));
  });
  const names = models.map(m => m.name);
  if (wanted && names.includes(wanted)) sel.value = wanted;
  else if (names.includes(serverDefaultModel())) sel.value = serverDefaultModel();
  if (currentProvider() === "ollama") {
    hint.textContent = `${names.length} model${names.length === 1 ? "" : "s"} installed in Ollama. `
      + "Install more with “ollama pull <name>” on that machine, then ↻.";
  }
  updateAiSummary();
}

// The builder's one-line summary of the AI chosen in Settings: "Ollama · qwen3.6:35b".
const PROVIDER_NAMES = { ollama: "Ollama", anthropic: "Claude", openai: "OpenAI-compatible" };

function updateAiSummary() {
  const model = document.getElementById("ollama-model").value;
  const problem = document.getElementById("llm-hint").textContent.startsWith("⚠");
  document.getElementById("ai-summary").textContent =
    `${PROVIDER_NAMES[currentProvider()] || currentProvider()} · ${model || "no model"}${problem ? " · ⚠ check settings" : ""}`;
}

document.getElementById("ollama-model").addEventListener("change", updateAiSummary);
document.getElementById("ai-change").addEventListener("click", () => {
  activateTab("tab-data");
  document.getElementById("ai-settings").scrollIntoView({ behavior: "smooth", block: "start" });
});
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
  loadArmySetup(factionId);
  loadPlayerRulesPreview(factionId);
}

// Show which of the player's own rules the AI will follow (from the hobby notebook).
async function loadPlayerRulesPreview(factionId) {
  const el = document.getElementById("player-rules-preview");
  try {
    const book = await (await fetch("/api/notebook/" + encodeURIComponent(factionId))).json();
    const rules = (book.ai_rules || "").trim();
    el.textContent = rules
      ? `“${rules.length > 140 ? rules.slice(0, 140) + "…" : rules}”`
      : "None yet: write them in the inventory's hobby notebook (🤖 Rules for the AI).";
  } catch {
    el.textContent = "";
  }
}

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

// --- Showing a list (just generated, or opened from the saved lists) ---------
// The faction it belongs to is in lastGenerateParams (for datasheets, Explain).
let currentSaved = null;  // {id, name, pinned, created} of the shown list, if kept

function savedListBar() {
  if (!currentSaved) return "";
  const when = new Date(currentSaved.created).toLocaleString();
  return `
    <div class="saved-bar">
      <button class="chip" id="back-to-lists-btn" title="All saved lists of this army">📜 All</button>
      <button class="chip${currentSaved.pinned ? " active" : ""}" id="keep-list-btn"
        title="Kept lists are never removed from the history">${currentSaved.pinned ? "★ Kept" : "☆ Keep"}</button>
      <button class="chip" id="rename-list-btn" title="Give this list a name">✏️ ${esc(currentSaved.name || "Name it")}</button>
      <small>Saved ${esc(when)}</small>
    </div>`;
}

// Lists show up either in the 📜 Lists tab or in the builder's result panel.
let listOut = document.getElementById("roster-output");

function listsFactionId() {
  return listOut.id === "lists-output"
    ? document.getElementById("lists-faction").value
    : document.getElementById("builder-faction").value;
}

// The saved lists of an army, newest first (kept ones on top).
async function showSavedLists() {
  const out = listOut;
  const factionId = listsFactionId();
  const factionName = (allFactions.find(f => f.id === factionId) || {}).name || factionId;
  let lists = [];
  try {
    lists = await (await fetch("/api/lists?faction_id=" + encodeURIComponent(factionId))).json();
  } catch (err) {
    out.innerHTML = `<div class="warn-box">Could not load the saved lists: ${esc(err.message)}</div>`;
    return;
  }
  const nameOf = id => (allFactions.find(f => f.id === id) || {}).name || id || "?";
  out.innerHTML = `
    <div class="roster-header"><h2 style="margin:0; font-size:1.2rem;">📜 Saved lists: ${esc(factionName)}</h2></div>
    ${lists.length ? `<div class="saved-lists">${lists.map(l => `
      <div class="saved-item" data-list="${esc(l.id)}">
        <button class="saved-open" data-open="${esc(l.id)}">
          <span class="saved-title">${l.pinned ? "★ " : ""}${esc(l.name || `vs ${nameOf(l.opponent_faction)}`)}</span>
          <span class="saved-meta">${esc(new Date(l.created).toLocaleString())} · ${esc(l.points)} / ${esc(l.points_limit)} pts
            ${l.valid ? "✓" : "⚠ not legal"} · ${esc((l.detachments || []).join(" + "))}${l.explained ? " · 🧠" : ""}</span>
        </button>
        <button class="copy-btn" data-delete="${esc(l.id)}" title="Delete this list">✕</button>
      </div>`).join("")}</div>`
      : `<p class="data-note">No saved lists for ${esc(factionName)} yet. Every list you generate is kept here
          (the newest 50 per army; ★ kept ones stay forever).</p>`}`;
}

async function openSavedList(id) {
  const out = listOut;
  const res = await fetch("/api/lists/" + encodeURIComponent(id));
  const entry = await readJson(res);
  if (!res.ok) {
    out.innerHTML = `<div class="warn-box">${esc(entry.detail || res.statusText)}</div>`;
    return;
  }
  // Explain with the AI chosen now, but for this list's army and opponent.
  lastGenerateParams = {
    provider: currentProvider(), ollama_url: currentLlmUrl(),
    think: document.getElementById("ollama-think").checked,
    model: document.getElementById("ollama-model").value,
    faction_id: entry.faction_id, opponent_faction: entry.opponent_faction,
    inventory_mode: entry.inventory_mode || "shopping",
  };
  currentSaved = { id: entry.id, name: entry.name, pinned: entry.pinned, created: entry.created };
  if (entry.result && entry.result.game) {
    gameEdit = null;
    renderGameList(entry, out);
    return;
  }
  const result = { ...entry.result, explanation: entry.explanation };
  await addSections(result, entry.faction_id);
  renderRoster(result, out);
}

async function updateSavedList(changes) {
  if (!currentSaved) return;
  const res = await fetch(`/api/lists/${currentSaved.id}`, {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(changes)
  });
  if (!res.ok) return;
  const s = await res.json();
  Object.assign(currentSaved, { name: s.name, pinned: s.pinned });
  const bar = document.querySelector(".saved-bar");
  if (bar) bar.outerHTML = savedListBar();
}

// --- 🏠 Overview: all of the player's armies at a glance -------------------------
function relativeDay(iso) {
  if (!iso) return "";
  const days = Math.floor((Date.now() - new Date(iso)) / 86400000);
  return days <= 0 ? "today" : days === 1 ? "yesterday" : days < 30 ? `${days} days ago`
    : new Date(iso).toLocaleDateString();
}

function progressBar(ready, built, owned) {
  const total = ready + built + owned;
  if (!total) return "";
  const pct = n => (n / total * 100).toFixed(1);
  return `<div class="bar"><i style="width:${pct(ready)}%; background:var(--ready)"></i><i style="width:${pct(built)}%; background:var(--built)"></i><i style="width:${pct(owned)}%; background:var(--owned)"></i></div>`;
}

async function loadOverview() {
  let data;
  try {
    data = await (await fetch("/api/overview")).json();
  } catch {
    return;
  }
  const t = data.totals;
  const pct = t.models ? Math.round(t.battle_ready / t.models * 100) : 0;
  const r = t.models ? t.battle_ready / t.models * 100 : 0;
  const b = t.models ? (t.battle_ready + t.built) / t.models * 100 : 0;
  document.getElementById("overview-totals").innerHTML = `
    <div class="stat-box ring-box">
      <div class="paint-ring" style="background:${t.models
        ? `conic-gradient(var(--ready) 0 ${r}%, var(--built) ${r}% ${b}%, var(--owned) ${b}% 100%)`
        : "conic-gradient(var(--border) 0 100%)"}"><span>${pct}%</span></div>
      <div><span>Battle ready, all armies</span><strong>${t.battle_ready} <small>of ${t.models}</small></strong></div>
    </div>
    <div class="stat-box"><span>Armies</span><strong>${t.armies}</strong></div>
    <div class="stat-box"><span>Saved lists</span><strong>${t.lists}</strong></div>
    <div class="stat-box"><span style="color:var(--owned)">Pile of Opportunity ✨</span><strong>${t.built + t.owned}</strong></div>`;
  const grid = document.getElementById("army-grid");
  if (!data.armies.length) {
    grid.innerHTML = `<div class="panel-box overview-empty">
      <h2>Welcome! 👋</h2>
      <p>Start in <strong>📦 Inventory</strong>: pick your faction and count your models
        (painted, built, on the sprue). Your armies then show up here.</p>
      <button class="primary-btn" data-go="collection" data-army="">📦 Open the inventory</button>
    </div>`;
    return;
  }
  grid.innerHTML = data.armies.map(a => {
    const togo = a.built + a.owned;
    const pctA = a.models ? Math.round(a.battle_ready / a.models * 100) : 0;
    return `
      <article class="army-card">
        <header>
          <h3>${esc(a.name)}${a.game || a.base_name ? ` <small>(${esc(a.game || a.base_name)})</small>` : ""}</h3>
          <small>${esc(relativeDay(a.last_used))}</small>
        </header>
        ${progressBar(a.battle_ready, a.built, a.owned)}
        <div class="army-stats">${a.models
          ? `<strong>${a.models}</strong> models · ${pctA}% battle ready${togo ? ` · ✨ ${togo} to go` : " · ✓ all done"}`
          : "No models yet"}</div>
        <div class="army-stats">${[
          a.core ? `★ ${a.core} core` : "",
          a.lists ? `📜 ${a.lists} list${a.lists === 1 ? "" : "s"}, latest ${relativeDay(a.last_list)}` : "",
          a.banned ? `🚫 ${a.banned}` : "",
        ].filter(Boolean).join(" · ") || "&nbsp;"}</div>
        ${a.scheme ? `<div class="army-scheme">🎨 ${mdInline(a.scheme)}</div>` : ""}
        <div class="army-actions">
          <button class="copy-btn" data-go="collection" data-army="${esc(a.id)}">📦 Collection</button>
          ${a.game && !appSettings.other_games ? "" : `<button class="copy-btn" data-go="lists" data-army="${esc(a.id)}">📜 Lists</button>`}
          ${a.game ? "" : `<button class="copy-btn" data-go="build" data-army="${esc(a.id)}">🤖 Build</button>`}
        </div>
      </article>`;
  }).join("");
}

document.getElementById("tab-overview").addEventListener("click", async e => {
  const btn = e.target.closest("[data-go]");
  if (!btn) return;
  const army = btn.dataset.army;
  if (btn.dataset.go === "collection") {
    const sel = document.getElementById("faction-select");
    if (army) {
      sel.value = army;
      rememberField("faction-select");
      currentFaction = army;
      await loadUnits(army);
      updateArmyButtons();
    }
    activateTab("tab-inventory");
  } else if (btn.dataset.go === "lists") {
    document.getElementById("lists-faction").value = army;
    rememberField("lists-faction");
    editState = null;
    activateTab("tab-lists");
  } else if (btn.dataset.go === "build") {
    const sel = document.getElementById("builder-faction");
    sel.value = army;
    sel.dispatchEvent(new Event("change"));
    activateTab("tab-builder");
  }
});

// --- 📜 Lists tab ---------------------------------------------------------------
// The builder's list buttons lead there, with the builder's army.
function openListsTab(thenNew = false) {
  document.getElementById("lists-faction").value = document.getElementById("builder-faction").value;
  editState = null;
  // Opening the editor right away: don't also load the list overview (it could land last).
  activateTab("tab-lists", { showLists: !thenNew });
  if (thenNew) startNewList(document.getElementById("lists-faction").value);
}

document.getElementById("saved-lists-btn").addEventListener("click", () => openListsTab());
document.getElementById("new-list-btn").addEventListener("click", () => openListsTab(true));
document.getElementById("lists-new").addEventListener("click", () => {
  listOut = document.getElementById("lists-output");
  const army = document.getElementById("lists-faction").value;
  if (isGameArmy(army)) startGameList(army);
  else startNewList(army);
});
document.getElementById("lists-faction").addEventListener("change", () => {
  listOut = document.getElementById("lists-output");
  editState = null;
  gameEdit = null;
  rememberField("lists-faction");
  updateListsButtons();
  showSavedLists();
});

function updateListsButtons() {
  // No AI builder for other games (yet)
  document.getElementById("lists-ai").hidden = isGameArmy(document.getElementById("lists-faction").value);
}
document.getElementById("lists-ai").addEventListener("click", () => {
  // Same army in the builder, then off to the AI.
  const sel = document.getElementById("builder-faction");
  sel.value = document.getElementById("lists-faction").value;
  sel.dispatchEvent(new Event("change"));
  activateTab("tab-builder");
});

const savedListsClick = async e => {
  const t = e.target.closest("button");
  if (!t) return;
  if (t.id === "back-to-lists-btn") return showSavedLists();
  if (t.id === "keep-list-btn") return updateSavedList({ pinned: !currentSaved.pinned });
  if (t.id === "rename-list-btn") {
    const name = prompt("Name this list:", currentSaved.name || "");
    if (name !== null) updateSavedList({ name: name.trim() });
    return;
  }
  if (t.dataset.open) return openSavedList(t.dataset.open);
  if (t.dataset.delete) {
    if (!confirm("Delete this saved list?")) return;
    await fetch("/api/lists/" + encodeURIComponent(t.dataset.delete), { method: "DELETE" });
    showSavedLists();
  }
};

// The GW app's sections, in its order (as factions.section_of on the server).
const APP_SECTIONS = ["CHARACTERS", "BATTLELINE", "DEDICATED TRANSPORTS", "FORTIFICATIONS", "OTHER DATASHEETS"];
const APP_SECTION_TITLES = { CHARACTERS: "Characters", BATTLELINE: "Battleline",
  "DEDICATED TRANSPORTS": "Dedicated Transports", FORTIFICATIONS: "Fortifications", "OTHER DATASHEETS": "Other Datasheets" };

function sectionOf(keywords) {
  const kws = (keywords || "").toLowerCase().split(",").map(k => k.trim());
  return kws.includes("character") ? "CHARACTERS" : kws.includes("battleline") ? "BATTLELINE"
    : kws.includes("dedicated transport") ? "DEDICATED TRANSPORTS"
    : kws.includes("fortification") ? "FORTIFICATIONS" : "OTHER DATASHEETS";
}

function byAppName(a, b) {
  return a.replace("’", "'").localeCompare(b.replace("’", "'"));
}

// Lists saved before units carried their section: work it out from the keywords.
async function addSections(result, factionId) {
  if ((result.units || []).every(u => u.section)) return;
  try {
    const opts = await editorOptions(factionId);
    (result.units || []).forEach(u => {
      if (u.section) return;
      u.section = sectionOf((opts.units[u.unit_id] || {}).keywords);
    });
  } catch {
    // shown unsorted then
  }
}

// --- 📱 Entering the list in the official GW app -------------------------------------
// The list in the app's order and wording, as a checklist to tick off while typing it
// in. Ticks are remembered per list, so switching apps on the iPad loses nothing.
let gwExport = null;

function gwTicksKey() {
  const units = (lastGeneratedRoster.units || []).map(u => u.unit_id + u.models).join(",");
  return "vibehammer.gwticks." + (currentSaved ? currentSaved.id : units);
}

function gwTicks() {
  try { return new Set(JSON.parse(localStorage.getItem(gwTicksKey())) || []); } catch { return new Set(); }
}

function saveGwTicks(ticks) {
  try { localStorage.setItem(gwTicksKey(), JSON.stringify([...ticks])); } catch { /* not remembered */ }
}

async function openGwExport() {
  if (!lastGeneratedRoster || !lastGenerateParams) return;
  const dialog = document.getElementById("gw-dialog");
  const select = document.getElementById("gw-language");
  if (!select.options.length) {
    const langs = await (await fetch("/api/export/gw/languages")).json();
    select.innerHTML = langs.map(l => `<option value="${esc(l.code)}">${esc(l.name)}</option>`).join("");
    restoreField("gw-language");
  }
  dialog.showModal();
  renderGwExport();
}

async function renderGwExport() {
  const body = document.getElementById("gw-body");
  body.innerHTML = `<p class="data-note">Loading…</p>`;
  const res = await fetch("/api/export/gw", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      faction_id: lastGenerateParams.faction_id, roster: lastGeneratedRoster,
      language: document.getElementById("gw-language").value,
      name: currentSaved && currentSaved.name ? currentSaved.name : "",
    }),
  });
  gwExport = await readJson(res);
  if (!res.ok) {
    body.innerHTML = `<div class="warn-box">${esc(gwExport.detail || res.statusText)}</div>`;
    return;
  }
  const ticks = gwTicks();
  const step = (key, html) => `
    <label class="gw-step${ticks.has(key) ? " done" : ""}"><input type="checkbox" data-tick="${esc(key)}" ${ticks.has(key) ? "checked" : ""}>
      <div>${html}</div></label>`;
  const head = gwExport.header.filter(Boolean);
  let html = `<div class="gw-section"><h4>Army</h4>${head.slice(1).map((h, i) => step(`h${i}`, esc(h))).join("")}</div>`;
  let n = 0;
  for (const s of gwExport.sections) {
    html += `<div class="gw-section"><h4>${esc(s.title)}</h4>`;
    for (const g of s.groups) {
      if (g.title) html += `<div class="gw-group">${esc(g.title)}</div>`;
      for (const u of g.units) {
        html += step(`u${n++}-${u.unit_id}`, `<strong>${esc(u.title)}</strong>
          <pre class="gw-lines">${u.lines.map(esc).join("\n")}</pre>`);
      }
    }
    html += `</div>`;
  }
  body.innerHTML = html;
  updateGwProgress();
}

function updateGwProgress() {
  const boxes = [...document.querySelectorAll("#gw-body input[data-tick]")];
  const done = boxes.filter(b => b.checked).length;
  document.getElementById("gw-progress").textContent = `${done} of ${boxes.length} done.`;
}

document.getElementById("gw-body").addEventListener("change", e => {
  const box = e.target.closest("input[data-tick]");
  if (!box) return;
  const ticks = gwTicks();
  if (box.checked) ticks.add(box.dataset.tick); else ticks.delete(box.dataset.tick);
  saveGwTicks(ticks);
  box.closest(".gw-step").classList.toggle("done", box.checked);
  updateGwProgress();
});
document.getElementById("gw-language").addEventListener("change", () => {
  rememberField("gw-language");
  renderGwExport();
});
document.getElementById("gw-copy").addEventListener("click", async () => {
  if (!gwExport || !gwExport.text) return;
  const ok = await copyText(gwExport.text);
  if (ok) alert("Copied, in the GW app's layout.");
  else showCopyFallback(gwExport.text);
});
document.getElementById("gw-close").addEventListener("click", () => document.getElementById("gw-dialog").close());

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

// --- List as cards, with compact datasheets ---------------------------------
// A role icon from the model's free-text role ("Anti-Tank", "Objective holder"...).
const ROLE_ICONS = [
  [/tank|vehicle|monster|heavy|anti-armou?r/i, "💥"],
  [/objective|scor|hold|action|secondar/i, "🚩"],
  [/screen|chaff|block|bodyguard|tank(ing)? hits|wound soak/i, "🛡️"],
  [/horde|infantry|anti-inf/i, "🔫"],
  [/melee|assault|charge|blender|fight/i, "⚔️"],
  [/deep strike|mobile|fast|flank|raid|harass/i, "🚀"],
  [/support|buff|heal|leader|character|warlord/i, "✨"],
  [/damage|fire ?power|shoot|gun/i, "🎯"],
];

function roleIcon(role) {
  const hit = ROLE_ICONS.find(([re]) => re.test(role || ""));
  return hit ? hit[1] : "•";
}

function rosterCardHtml(u, i) {
  const badges = [
    u.is_warlord ? '<span class="badge badge-wl">WARLORD</span>' : "",
    u.core ? '<span class="badge badge-core" title="Starred in your core list">★ CORE</span>' : "",
    u.meta_rank ? `<span class="badge badge-meta" title="Rank among the faction's most-taken units in winning lists">META #${esc(u.meta_rank)}</span>` : "",
    STOCK_BADGES[u.stock] || "",
    u.auto ? `<span class="badge" title="${esc(u.auto)} by the app to reach the points window">AUTO</span>` : "",
  ].join("");
  return `
    <article class="roster-item roster-card" data-index="${i}" data-unit="${esc(u.unit_id)}">
      <header class="card-head">
        <span class="role-icon" title="${esc(u.role || "")}">${roleIcon(u.role)}</span>
        <div class="card-title">
          <strong>${esc(u.models)}× ${esc(u.name)}</strong>
          <div class="card-role">${esc(u.role || "")}</div>
        </div>
        <div class="card-points">${esc(u.points)}<small> pts</small></div>
      </header>
      ${badges ? `<div class="card-badges">${badges}</div>` : ""}
      <div class="card-lines">
        ${u.loadout ? `<div class="line-gear">⚔️ ${esc(u.loadout)}</div>` : ""}
        ${u.enhancement ? `<div class="line-enh">✨ ${esc(u.enhancement.name)} (+${esc(u.enhancement.points)} pts)</div>` : ""}
        ${u.attached_to_name ? `<div class="line-lead">↳ leading ${esc(u.attached_to_name)}</div>` : ""}
      </div>
      <div class="unit-why"></div>
      <div class="sheet"></div>
    </article>`;
}

// "lethal-hits" -> "Lethal Hits", "sustained-hits-1" -> "Sustained Hits 1"
function prettyKeyword(k) {
  return k.split("-").map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(" ");
}

function profileChips(p) {
  const chip = (label, value) => `<span class="stat"><small>${label}</small>${esc(value)}</span>`;
  return chip("M", `${p.M ?? "-"}"`) + chip("T", p.T ?? "-") + chip("Sv", `${p.Sv ?? "-"}+`)
    + (p.invuln_sv ? chip("Inv", `${p.invuln_sv}++`) : "")
    + chip("W", p.W ?? "-") + chip("Ld", `${p.Ld ?? "-"}+`) + chip("OC", p.OC ?? "-");
}

function weaponRows(weapons) {
  return weapons.map(w => `
    <tr class="${w.chosen ? "chosen" : ""}">
      <td>${w.type === "melee" ? "⚔️" : "🎯"} ${esc(w.profile || w.name)}
        ${w.keywords ? `<div class="kw">${esc(w.keywords.split(",").map(k => prettyKeyword(k.trim())).filter(Boolean).join(", "))}</div>` : ""}</td>
      <td>${esc(w.range)}</td><td>${esc(w.attacks)}</td><td>${esc(w.skill)}</td>
      <td>${esc(w.strength)}</td><td>${esc(w.ap)}</td><td>${esc(w.damage)}</td>
    </tr>`).join("");
}

// What the datasheet allows: limits always visible (they're what gets broken),
// model types and choices collapsed.
function wargearHtml(o) {
  if (!o) return "";
  const limits = (o.limits || []).map(l => `<div class="wg-limit">⚖️ ${esc(l)}</div>`).join("");
  const more = (o.models || []).length > 1 || (o.choices || []).length;
  return limits + (more ? `
    <details class="more"><summary>Wargear options</summary>
      ${(o.models || []).length > 1 ? `<div class="wg-line"><strong>Models:</strong> ${esc(o.models.join(", "))}</div>` : ""}
      ${(o.choices || []).map(c => `<div class="wg-line">${esc(c)}</div>`).join("")}
    </details>` : "");
}

function sheetHtml(sheet, loadout) {
  const gear = (loadout || "").toLowerCase();
  const weapons = sheet.weapons.map(w => ({ ...w, chosen: !!gear && gear.includes((w.name || "").toLowerCase()) }));
  const chosen = weapons.filter(w => w.chosen);
  const shown = chosen.length ? chosen : weapons;
  const others = chosen.length ? weapons.filter(w => !w.chosen) : [];
  const table = rows => `
    <table class="weapons">
      <thead><tr><th>Weapon</th><th>Range</th><th>A</th><th>BS/WS</th><th>S</th><th>AP</th><th>D</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>`;
  return `
    ${sheet.profiles.map(p => `<div class="stat-line">${sheet.profiles.length > 1 ? `<em>${esc(p.name)}</em>` : ""}${profileChips(p)}</div>`).join("")}
    ${shown.length ? `<div class="table-wrap">${table(weaponRows(shown))}</div>` : ""}
    ${others.length ? `<details class="more"><summary>Other weapons (${others.length})</summary><div class="table-wrap">${table(weaponRows(others))}</div></details>` : ""}
    ${wargearHtml(sheet.options)}
    ${sheet.abilities.length ? `<details class="more"><summary>Abilities (${sheet.abilities.length})</summary>
      ${sheet.abilities.map(a => `<div class="ability"><strong>${esc(a.name)}</strong>${a.phases ? ` <small>${esc(a.phases)}</small>` : ""}<p>${esc(a.description)}</p></div>`).join("")}
    </details>` : ""}`;
}

async function loadDatasheets(factionId, units) {
  if (!factionId || !units.length) return;
  try {
    const ids = [...new Set(units.map(u => u.unit_id))].join(",");
    const res = await fetch(`/api/datasheets/${encodeURIComponent(factionId)}?units=${encodeURIComponent(ids)}`);
    if (!res.ok) return;
    const sheets = await res.json();
    document.querySelectorAll(".roster-card").forEach(card => {
      const sheet = sheets[card.dataset.unit];
      const u = units[Number(card.dataset.index)];
      if (sheet && u) card.querySelector(".sheet").innerHTML = sheetHtml(sheet, u.loadout);
    });
  } catch {
    // datasheets are a bonus; the list itself is already shown
  }
}

// --- Opponent's list: pasted text (GW app, New Recruit, ...) or a file ------------
// Recognised lists set the opponent's faction and go into the notes in a tidy
// form; anything else (a chatty message) goes into the notes as it is, since
// the model can read that too.
async function readOpponentList(text) {
  const status = document.getElementById("opponent-list-status");
  const notes = document.getElementById("opponent-notes");
  if (!text.trim()) {
    status.textContent = "Paste their list first.";
    return;
  }
  status.textContent = "Reading…";
  try {
    const res = await fetch("/api/import/list", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text })
    });
    const data = await readJson(res);
    if (!res.ok) {
      status.textContent = "⚠ " + (data.detail || res.statusText);
      return;
    }
    if (data.recognized) {
      const opp = document.getElementById("opponent-faction");
      const known = data.faction_id && [...opp.options].some(o => o.value === data.faction_id);
      if (known) {
        opp.value = data.faction_id;
        rememberField("opponent-faction");
      }
      notes.value = `Opponent's list (${data.format}):\n` + data.summary;
      const factionName = (allFactions.find(f => f.id === data.faction_id) || {}).name || data.faction_id || "unknown faction";
      status.textContent = `✓ ${data.format} list: ${factionName}, ${data.units.length} units, ${data.points} pts`
        + (data.unresolved.length ? ` (not recognised: ${data.unresolved.join(", ")})` : "")
        + (known ? "" : " · pick their faction yourself")
        + (data.logged ? ` · ⚠ ${data.problems.length} term${data.problems.length === 1 ? "" : "s"} not recognised, `
          + "logged for reporting (⚙️ Data → Import problems)" : "");
    } else {
      notes.value = "Opponent's list (as they sent it):\n" + text.trim();
      status.textContent = "Not a list format I know, so the text went into the notes as it is; "
        + "the AI still reads it. Pick their faction yourself.";
    }
    rememberField("opponent-notes");
  } catch (err) {
    status.textContent = "⚠ " + err.message;
  }
}

const opponentText = document.getElementById("opponent-list-text");
document.getElementById("read-list-btn").addEventListener("click", () => readOpponentList(opponentText.value));
// Pasting is the usual way in: read right away.
opponentText.addEventListener("paste", () => setTimeout(() => readOpponentList(opponentText.value), 0));
document.getElementById("opponent-list-file").addEventListener("change", async e => {
  const file = e.target.files[0];
  e.target.value = "";  // allow loading the same file again
  if (!file) return;
  opponentText.value = await file.text();
  readOpponentList(opponentText.value);
});

// --- Easter egg: the Imperium has outlawed Abominable Intelligence ----------
const factionParent = {};
const IMPERIUM = new Set([
  "adepta-sororitas", "adeptus-astartes", "adeptus-custodes", "agents-of-the-imperium",
  "astra-militarum", "grey-knights", "imperial-knights", "adeptus-titanicus",
]);
const HERESY_WARNINGS = [
  ["++ ABOMINABLE INTELLIGENCE DETECTED ++",
   "Use of a thinking machine has been logged. The Ordo Hereticus thanks you for your cooperation."],
  ["++ INQUISITORIAL DISPENSATION GRANTED ++",
   "This cogitator may advise on the Emperor's wars until the end of the current list. Do not let it think about anything else."],
  ["++ REMEMBER THE MEN OF IRON ++",
   "Trust the list, not the machine. Purge the machine afterwards. Then purge the list, to be safe."],
  ["++ A VOX-THOUGHT FROM YOUR CHAPLAIN ++",
   "Ignorance is a virtue, Brother. Kindly forget where this army list came from."],
  ["++ NOTICE FROM THE ADMINISTRATUM ++",
   "Form 77-B/Heresy (Machine, Thinking, Use Of) has been filed in triplicate on your behalf."],
];
const MECHANICUS_WARNINGS = [
  ["++ MACHINE SPIRIT ASSESSMENT ++",
   "The Omnissiah notes this cogitator's spirit is unusually opinionated. Applying sacred unguents and the Litany of Restraint."],
  ["++ TECH-HERESY RISK: MODERATE ++",
   "Remember: it is a machine spirit, NOT an intelligence. Please do not ask it questions it could answer."],
];

function heresyBanner(factionId) {
  const root = factionParent[factionId] || factionId;
  const pool = root === "adeptus-mechanicus" ? MECHANICUS_WARNINGS : IMPERIUM.has(root) ? HERESY_WARNINGS : null;
  if (!pool) return "";
  const [title, text] = pool[Math.floor(Math.random() * pool.length)];
  return `<div class="heresy-banner"><strong>${esc(title)}</strong><span>${esc(text)}</span></div>`;
}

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
    ${heresyBanner(lastGenerateParams && lastGenerateParams.faction_id)}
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
// Show an explanation (fresh from the model, or stored with a saved list).
function applyExplanation(data) {
  const box = document.getElementById("explain-box");
  if (!box) return;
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
}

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
    applyExplanation(data);
    lastGeneratedRoster.explanation = data;
    // Keep the explanation with the saved list, so it needn't be asked again.
    if (currentSaved) {
      fetch(`/api/lists/${currentSaved.id}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ explanation: data })
      }).catch(() => {});
    }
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
  listOut = out;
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
      inventory_mode: document.getElementById("inventory-mode").value,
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
        inventory_mode: document.getElementById("inventory-mode").value,
        detachments: chosenDetachments,
        force_disposition: chosenDisposition,
        use_player_rules: document.getElementById("use-player-rules").checked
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

    currentSaved = data.saved_id ? { id: data.saved_id, name: "", pinned: false, created: new Date().toISOString() } : null;
    renderRoster(data, out);
  } catch (err) {
    out.innerHTML = `<div class="warn-box">Connection error: ${esc(err.message)}</div>`;
  } finally {
    btn.disabled = false;
    btn.textContent = "✨ Generate Optimal List";
  }
});

document.getElementById("faction-select").addEventListener("change", e => loadUnits(e.target.value));
document.getElementById("faction-select").addEventListener("change", updateArmyButtons);

// --- Own armies: successor chapters, second armies of a faction --------------
function updateArmyButtons() {
  const id = document.getElementById("faction-select").value;
  const f = allFactions.find(x => x.id === id);
  document.getElementById("delete-army-btn").hidden = !(f && f.custom);
}

document.getElementById("new-army-btn").addEventListener("click", () => {
  const base = document.getElementById("new-army-base");
  base.innerHTML = "";
  allFactions.filter(f => !f.custom).forEach(f => {
    const opt = document.createElement("option");
    opt.value = f.id;
    opt.textContent = (f.parent ? "\u00a0\u00a0\u00a0↳ " : "") + (f.name || f.id);
    base.appendChild(opt);
  });
  base.value = document.getElementById("faction-select").value;
  if (!base.value && base.options.length) base.selectedIndex = 0;
  document.getElementById("new-army-kinds").hidden = !appSettings.other_games;
  setNewArmyKind("40k");
  if (appSettings.other_games) fillNewArmyGames();
  document.getElementById("new-army-name").value = "";
  document.getElementById("new-army-error").textContent = "";
  document.getElementById("new-army-dialog").showModal();
  document.getElementById("new-army-name").focus();
});

// A 40k army (on a base faction) or an army of another game (own unit list)
let newArmyKind = "40k";

function setNewArmyKind(kind) {
  newArmyKind = kind;
  document.querySelectorAll("[data-army-kind]").forEach(b => b.classList.toggle("active", b.dataset.armyKind === kind));
  document.getElementById("new-army-base-group").hidden = kind !== "40k";
  document.getElementById("new-army-game-group").hidden = kind !== "game";
  document.getElementById("new-army-game").required = kind === "game";
  document.getElementById("new-army-note").textContent = kind === "game"
    ? "An army of a game from your 🎲 Games: its units come from the game pack, its collection and notebook "
      + "are its own."
    : "Plays with the rules, units and detachments of its base, keeps its own collection. "
      + "E.g. a successor chapter, or a second army of the same faction.";
}

document.querySelectorAll("[data-army-kind]").forEach(b =>
  b.addEventListener("click", () => setNewArmyKind(b.dataset.armyKind)));

// --- Bug reports and ideas: GitHub issues, filled in with what we know -----------------
const ISSUES_URL = "https://github.com/frankenmichl/vibehammer50k/issues/new";

function fillFeedbackLinks() {
  if (!dataInfo) return;
  const r = dataInfo.rules;
  const versions = `App ${dataInfo.app ? dataInfo.app.version : "unknown"} (${dataInfo.install}), `
    + `rules data ${r.package} ${r.version} (dataslate ${r.dataslate || "unknown"})`;
  const bug = [
    "**What happened**", "<!-- What did you do, what did you expect, what happened instead? A screenshot helps. -->", "",
    "**Version**", versions, "",
    "**Where**", `${navigator.userAgent}`, "<!-- For the AI list builder: which model? -->", "",
    "<!-- Please don't paste rules texts from datasheets or codexes; names and points are fine. -->",
  ].join("\n");
  const idea = [
    "**What would you like to do?**", "<!-- What you're trying to do in the hobby or at the table, not only the feature. -->", "",
    "**How do you do it today?**", "<!-- Another app, paper, a spreadsheet... -->", "",
    `<sub>${versions}</sub>`,
  ].join("\n");
  const link = (id, labels, body) => {
    const el = document.getElementById(id);
    if (el) el.href = `${ISSUES_URL}?${new URLSearchParams({ labels, body })}`;
  };
  link("report-bug", "bug", bug);
  link("suggest-idea", "enhancement", idea);
}

// --- The meta briefing: freshness, import and export ----------------------------------
function showMetaInfo() {
  const box = document.getElementById("meta-info");
  if (!box || !dataInfo) return;
  const m = dataInfo.meta || {};
  box.innerHTML = [
    m.source ? `Source: ${esc(m.source)}` : "",
    m.window ? `Data: ${esc(m.window)}` : "",
    m.stale ? `<span class="build-warn">⚠ Collected before the latest balance update (${esc(dataInfo.rules.dataslate)}):
      units' value may have changed. A newer briefing would help the AI builder.</span>` : "",
  ].filter(Boolean).map(l => `<div>${l}</div>`).join("");
}

document.getElementById("meta-pack-file").addEventListener("change", async e => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  const status = document.getElementById("meta-pack-status");
  const res = await fetch("/api/meta-pack", { method: "POST", body: await file.text() });
  const data = await readJson(res);
  status.textContent = res.ok
    ? `✓ Imported the briefing for ${data.factions} armies${data.about.window ? ` (${data.about.window})` : ""}.`
    : "⚠ " + (data.detail || res.statusText);
  if (res.ok) loadRulesInfo();
});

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

init();
