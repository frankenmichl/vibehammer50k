// Showing a list and the saved lists.
// Part of the app's script, split into files that load in order (see index.html);
// top-level code may only use what an earlier file (or this one) defines.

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
