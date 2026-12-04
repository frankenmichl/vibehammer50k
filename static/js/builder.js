// 🤖 AI builder: opponent lists, generation with live progress, explain, copy.
// Part of the app's script, split into files that load in order (see index.html);
// top-level code may only use what an earlier file (or this one) defines.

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
document.getElementById("faction-select").addEventListener("change", () => updateArmyButtons());   // defined in armies.js
