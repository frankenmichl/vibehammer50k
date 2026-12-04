// Own armies, bug report and idea links, the meta briefing.
// Part of the app's script, split into files that load in order (see index.html);
// top-level code may only use what an earlier file (or this one) defines.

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
