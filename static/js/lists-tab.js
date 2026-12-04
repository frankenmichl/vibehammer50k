// 📜 Lists tab, the GW app's sections, the 📱 GW checklist.
// Part of the app's script, split into files that load in order (see index.html);
// top-level code may only use what an earlier file (or this one) defines.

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
