// Basics: the request header, helpers, tabs.
// Part of the app's script, split into files that load in order (see index.html);
// top-level code may only use what an earlier file (or this one) defines.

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
