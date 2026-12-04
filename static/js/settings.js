// ⚙️ Settings: backups, rules data, import problems, remembered fields, the AI model.
// Part of the app's script, split into files that load in order (see index.html);
// top-level code may only use what an earlier file (or this one) defines.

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
  const army = (allFactions.find(f => f.id === factionId) || {}).name || factionId;
  document.getElementById("meta-source").textContent = meta.inherited
    ? `The general ${meta.source_name} briefing: ${army} has none of its own yet. Saving makes one for ${army}; `
      + `naming its own units there (e.g. in the synergies) makes the AI rely on it instead of asking for ${army} units.`
    : (meta.source_faction ? "" : `No briefing for ${army} yet: what you save here is all the AI gets.`);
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
