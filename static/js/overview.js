// 🏠 Overview of all armies.
// Part of the app's script, split into files that load in order (see index.html);
// top-level code may only use what an earlier file (or this one) defines.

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
