// Lists as cards with compact datasheets.
// Part of the app's script, split into files that load in order (see index.html);
// top-level code may only use what an earlier file (or this one) defines.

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
