let currentFaction = "";
let allUnits = [];
let onlyOwned = false;
let lastGeneratedRoster = null;

function esc(str) {
  return String(str || "")
    .replace(/&/g, "&")
    .replace(/</g, "<")
    .replace(/>/g, ">")
    .replace(/"/g, "\"");
}

document.querySelectorAll(".tab-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach(p => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(btn.dataset.tab).classList.add("active");
  });
});

async function loadOllamaModels() {
  const url = document.getElementById("ollama-url").value;
  const sel = document.getElementById("ollama-model");
  try {
    const res = await fetch("/api/ollama/models?ollama_url=" + encodeURIComponent(url));
    const models = await res.json();
    if (Array.isArray(models) && models.length > 0) {
      sel.innerHTML = "";
      models.forEach(m => {
        const opt = document.createElement("option");
        opt.value = m;
        opt.textContent = m;
        sel.appendChild(opt);
      });
    }
  } catch (e) {
    console.warn("Could not fetch Ollama models:", e);
  }
}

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
        ? "★ " + f.id + " (" + f.total_models + " models)"
        : f.id;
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
      .sort((a, b) => a.id.localeCompare(b.id))
      .forEach(f => {
        const opt = document.createElement("option");
        opt.value = f.id;
        opt.textContent = f.id;
        oppSel.appendChild(opt);
      });
  }
}

async function init() {
  await populateFactionDropdowns(false);
  const sel = document.getElementById("faction-select");
  if (sel.options.length > 0) {
    currentFaction = sel.value;
    await loadUnits(currentFaction);
    await loadMetaForBuilderFaction(document.getElementById("builder-faction").value);
  }
  loadOllamaModels();
}

async function loadUnits(factionId) {
  currentFaction = factionId;
  const res = await fetch("/api/units/" + encodeURIComponent(factionId));
  allUnits = await res.json();
  render();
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
  document.getElementById("stat-built").textContent = built;
  document.getElementById("stat-owned").textContent = owned;
}

async function saveUnit(u) {
  const statusEl = document.getElementById("save-status");
  statusEl.textContent = "Saving...";
  statusEl.style.color = "#f59e0b";
  await fetch("/api/inventory/update", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      faction_id: currentFaction,
      unit_id: u.unit_id,
      unit_name: u.name,
      battle_ready: u.battle_ready,
      built: u.built,
      owned: u.owned,
      magnetized: u.magnetized,
      built_loadouts: u.built_loadouts || [],
      notes: u.notes
    })
  });
  statusEl.textContent = "✓ Saved to inventory.json";
  statusEl.style.color = "#10b981";
  updateStats();
  await populateFactionDropdowns(true);
}

function render() {
  updateStats();
  const q = document.getElementById("search-input").value.toLowerCase();
  const container = document.getElementById("units-list");
  container.innerHTML = "";

  const filtered = allUnits.filter(u => {
    const matchesQuery = u.name.toLowerCase().includes(q) || (u.keywords && u.keywords.toLowerCase().includes(q));
    const hasModels = (u.battle_ready + u.built + u.owned) > 0;
    return matchesQuery && (!onlyOwned || hasModels);
  });

  filtered.forEach(u => {
    let wargearHtml = "";
    if (u.magnetized) {
      wargearHtml = `<div class="mag-badge">🧲 Magnetized — all loadouts unlocked</div>`;
    } else if (u.weapon_names && u.weapon_names.length > 0) {
      const selectedSet = new Set(u.built_loadouts || []);
      const pills = u.weapon_names.map(w => {
        const activeCls = selectedSet.has(w) ? "selected" : "";
        return `<span class="gear-pill ${activeCls}" data-weapon="${esc(w)}">${esc(w)}</span>`;
      }).join("");
      wargearHtml = `<div class="wargear-pills" title="Click weapons glued onto static models">${pills}</div>`;
    }

    const card = document.createElement("div");
    card.className = "unit-card";
    card.innerHTML = `
      <div class="unit-info">
        <div class="unit-name">${esc(u.name)}</div>
        <div class="unit-meta">Points: ${esc(u.points)} | ${esc(u.keywords || "No keywords")}</div>
        ${wargearHtml}
        <div class="extra">
          <label class="mag"><input type="checkbox" ${u.magnetized ? "checked" : ""}> Magnetized</label>
          <input type="text" placeholder="Notes (e.g. paint scheme, proxy)..." value="${esc(u.notes)}">
        </div>
      </div>
      <div class="counters">
        <div class="counter-group">
          <span class="counter-label lbl-ready">Battle Ready</span>
          <div class="btn-row">
            <button class="step-btn" data-field="battle_ready" data-delta="-1">-</button>
            <span class="count-val">${u.battle_ready}</span>
            <button class="step-btn" data-field="battle_ready" data-delta="1">+</button>
          </div>
        </div>
        <div class="counter-group">
          <span class="counter-label lbl-built">Built</span>
          <div class="btn-row">
            <button class="step-btn" data-field="built" data-delta="-1">-</button>
            <span class="count-val">${u.built}</span>
            <button class="step-btn" data-field="built" data-delta="1">+</button>
          </div>
        </div>
        <div class="counter-group">
          <span class="counter-label lbl-owned">Owned</span>
          <div class="btn-row">
            <button class="step-btn" data-field="owned" data-delta="-1">-</button>
            <span class="count-val">${u.owned}</span>
            <button class="step-btn" data-field="owned" data-delta="1">+</button>
          </div>
        </div>
      </div>
    `;

    card.querySelectorAll("button[data-field]").forEach(btn => {
      btn.addEventListener("click", () => {
        const field = btn.dataset.field;
        const delta = parseInt(btn.dataset.delta, 10);
        u[field] = Math.max(0, u[field] + delta);
        btn.parentElement.querySelector(".count-val").textContent = u[field];
        saveUnit(u);
      });
    });

    card.querySelectorAll(".gear-pill").forEach(pill => {
      pill.addEventListener("click", () => {
        const w = pill.dataset.weapon;
        const list = new Set(u.built_loadouts || []);
        if (list.has(w)) {
          list.delete(w);
          pill.classList.remove("selected");
        } else {
          list.add(w);
          pill.classList.add("selected");
        }
        u.built_loadouts = Array.from(list);
        saveUnit(u);
      });
    });

    const magBox = card.querySelector("input[type='checkbox']");
    magBox.addEventListener("change", () => {
      u.magnetized = magBox.checked;
      saveUnit(u);
      render();
    });

    const noteInput = card.querySelector(".extra input[type='text']");
    noteInput.addEventListener("change", () => { u.notes = noteInput.value; saveUnit(u); });

    container.appendChild(card);
  });
}

function copyRosterText() {
  if (!lastGeneratedRoster) return;
  const r = lastGeneratedRoster;
  const lines = [
    `Detachment: ${r.detachment}`,
    `Points: ${r.total_points} / ${r.points_limit}`,
    ""
  ];
  r.units.forEach(u => {
    const wl = u.is_warlord ? " [WARLORD]" : "";
    const gear = u.loadout ? ` - ${u.loadout}` : "";
    lines.push(`${u.models}x ${u.name}${wl}${gear} (${u.points} pts)`);
  });
  if (r.enhancements && r.enhancements.length > 0) {
    lines.push("", "Enhancements:");
    r.enhancements.forEach(e => {
      lines.push(`- ${e.name} on ${e.bearer_name} (+${e.points} pts)`);
    });
  }
  navigator.clipboard.writeText(lines.join(String.fromCharCode(10)));
  alert("Army list copied to clipboard!");
}

document.getElementById("save-meta-btn").addEventListener("click", async () => {
  const factionId = document.getElementById("builder-faction").value;
  const splitLines = id => document.getElementById(id).value.split(String.fromCharCode(10)).map(s => s.trim()).filter(Boolean);
  await fetch("/api/meta/" + encodeURIComponent(factionId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      preferred_detachments: splitLines("meta-detachments"),
      core_combos: splitLines("meta-combos"),
      avoid_units: splitLines("meta-avoid")
    })
  });
  const statusEl = document.getElementById("save-status");
  statusEl.textContent = "✓ Meta briefing saved";
  statusEl.style.color = "#10b981";
});

document.getElementById("generate-btn").addEventListener("click", async () => {
  const btn = document.getElementById("generate-btn");
  const out = document.getElementById("roster-output");
  btn.disabled = true;
  btn.textContent = "⏳ Analyzing matchup & building roster...";
  out.innerHTML = `<div style="text-align:center; padding:50px; color:var(--muted);">Evaluating 11th-edition meta synergies, wargear & enhancements...</div>`;

  try {
    const res = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ollama_url: document.getElementById("ollama-url").value,
        model: document.getElementById("ollama-model").value,
        faction_id: document.getElementById("builder-faction").value,
        opponent_faction: document.getElementById("opponent-faction").value,
        opponent_notes: document.getElementById("opponent-notes").value,
        points_limit: parseInt(document.getElementById("points-limit").value, 10),
        inventory_mode: document.getElementById("inventory-mode").value
      })
    });

    const data = await res.json();
    if (!res.ok) {
      out.innerHTML = `<div class="warn-box"><strong>Error:</strong> ${esc(data.detail || "Unknown error")}</div>`;
      return;
    }

    lastGeneratedRoster = data;
    let html = `
      <div class="roster-header">
        <div>
          <h2 style="margin:0; font-size:1.2rem;">${esc(data.detachment)}</h2>
          <div style="font-size:0.85rem; color:var(--muted); margin-top:4px;">
            Points: <strong style="color:#10b981;">${data.total_points} / ${data.points_limit}</strong> (Attempts: ${data.attempts})
          </div>
        </div>
        <button class="copy-btn" onclick="copyRosterText()">📋 Copy List</button>
      </div>
    `;

    if (data.warnings && data.warnings.length > 0) {
      html += `<div class="warn-box"><strong>Validation Warnings:</strong><ul>${data.warnings.map(w => `<li>${esc(w)}</li>`).join("")}</ul></div>`;
    }

    if (data.strategy) {
      html += `<p style="background:#12141a; padding:12px; border-radius:8px; font-size:0.92rem; line-height:1.5; margin-top:0;"><strong>Tactical Gameplan:</strong> ${esc(data.strategy)}</p>`;
    }

    data.units.forEach(u => {
      const gearLine = u.loadout ? `<div style="font-size:0.82rem; color:#93c5fd; margin-top:2px;">⚔️ ${esc(u.loadout)}</div>` : "";
      html += `
        <div class="roster-item">
          <div>
            <strong>${u.models}× ${esc(u.name)}</strong>
            ${u.is_warlord ? '<span class="badge badge-wl">WARLORD</span>' : ''}
            ${gearLine}
            <div style="font-size:0.8rem; color:var(--muted); margin-top:2px;">${esc(u.role)}</div>
          </div>
          <div style="font-weight:700; color:#e5e7eb;">${u.points} pts</div>
        </div>
      `;
    });

    if (data.enhancements && data.enhancements.length > 0) {
      html += `<div style="margin-top:12px; margin-bottom:6px; font-weight:600; font-size:0.9rem; color:#c4b5fd;">✨ Enhancements</div>`;
      data.enhancements.forEach(e => {
        html += `
          <div class="roster-item" style="border-color:#4c1d95;">
            <div><strong>${esc(e.name)}</strong> <span style="font-size:0.82rem; color:var(--muted);">→ ${esc(e.bearer_name)}</span></div>
            <div style="font-weight:700; color:#c4b5fd;">+${e.points} pts</div>
          </div>
        `;
      });
    }

    if (data.gaps && data.gaps.length > 0) {
      html += `<div class="gap-box"><strong>🛠️ Hobby & Shopping Checklist:</strong><ul style="margin:8px 0 0 0; padding-left:20px; font-size:0.9rem;">`;
      data.gaps.forEach(g => {
        const tasks = [];
        if (g.to_paint > 0) tasks.push(`${g.to_paint}× to paint`);
        if (g.to_build > 0) tasks.push(`${g.to_build}× to build & paint`);
        if (g.to_buy > 0) tasks.push(`<strong style="color:#f87171;">${g.to_buy}× to buy</strong>`);
        html += `<li><strong>${esc(g.name)}</strong> (need ${g.needed}, ready ${g.battle_ready}): ${tasks.join(", ")}</li>`;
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
document.getElementById("refresh-models-btn").addEventListener("click", loadOllamaModels);
document.getElementById("filter-owned-btn").addEventListener("click", e => {
  onlyOwned = !onlyOwned;
  e.target.classList.toggle("active", onlyOwned);
  render();
});

init();
