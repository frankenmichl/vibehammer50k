# Notes for AI coding agents (and human contributors)

Vibehammer 50.000 is a free, self-hosted Warhammer 40,000 collection tracker and
"bring your own AI" army list builder. Read `README.md` for what it does and how
it runs; this file holds the rules for working on it.

## Branches, pull requests and commits

- **No direct commits or pushes to `master`.** Work on a branch per topic
  (`models-and-context`, `fix-wargear-save`), push it, and open a pull request
  into `master`; it is merged when the tests in it pass and it has been
  looked at. Releases are tagged on `master` (see README, Installation).
- One topic per pull request. Link the issue it closes ("Closes #3").
- Plain commit messages: a short subject, then a body explaining *why*.
- **No AI attribution in commits or pull requests:** no `Co-Authored-By:` line
  for an AI, no session links (`Claude-Session: ...`), no "Generated with" footer.
- One topic per commit where practical. Run `make test` before committing; all
  tests must pass.

## Rules data and other people's content

- **Never commit or ship rules texts.** Rules data comes from the `wh40kdc`
  package and is built locally into `wh40k.db` (git-ignored). The container image
  builds it on first start; it must never be baked into the image.
- Real list exports (`samples/`, git-ignored) can contain rules texts. Test
  fixtures made from them must be stripped to names, points and structure.
- No export to New Recruit: its import needs New Recruit's internal ids, which
  can't be derived. Reading New Recruit (and other) exports is fine.
- No paint database: players keep their paints in dedicated apps.
- Other games come as **game packs** the players make or share (`game_packs.py`):
  names, sections, squad sizes, points. Never ship a pack with the app, never
  build on taken-down community data (BSData), and don't add free-text fields
  to the pack format (they invite pasted rules texts).
- Lists exported from the GW app in other languages are translated with the
  label tables in `gw_languages.json`. Add terms only from real exports (issues
  with an attached import-problem log); never guess translations. Each new
  sample should become a test fixture (names and points only).

## Player data

- Everything a player enters lives in the data directory (`VIBEHAMMER_DATA`,
  default: the project folder): `inventory.json`, `lists.json`, their meta edits,
  `backups/`. None of it is committed.
- Anything new that stores player data must be part of backups (`backup.py`) and
  of the daily snapshots.
- **API keys never go into player data or backups**; they only live in the
  server's environment. `tests/test_backup.py` guards this. If per-user keys are
  ever stored, backups must redact them by default.
- `OPENAI_API_KEY` is only ever sent to `OPENAI_BASE_URL`, never to a URL that
  came from the browser.

## Product principles

- The list builder gives a **strong starting list**, not the final one: players
  adjust it (an enhancement here, wargear there). Don't spend effort or model
  round trips on squeezing out the last points.
- Prefer app-side fixes (validation, repairs in `repair.py`) over more model
  round trips; the local model is slow.
- Mind the local model's context (`OLLAMA_NUM_CTX`, 24,576 tokens by default):
  prompt, answer and one retry must fit, or Ollama silently drops the start of
  the conversation, rules included. Big armies are kept in budget by
  `fit_candidates` in `prompts.py`; check prompt sizes
  (`tests/test_prompt_budget.py`) when adding anything to the prompt.
- When a list is short on points, tell the model concretely what fits
  (`point_suggestions`); a bare "add N points" makes it pad with the cheapest
  unit.
- The model can't add up a list: asked for a total it makes one up (about 400
  points too high). The `running_total` per unit in the prompt's JSON lets it
  add two numbers at a time and fill the points itself; keep it. Check prompt
  changes with `make eval`, twice: single runs vary by ±100 points.
- Positive hobby language: unbuilt and unpainted models are the **"Pile of
  Opportunity"**, never the "Pile of Shame".
- The frontend is plain JavaScript in `static/js/`, files loaded in order by
  `index.html` into one global scope. Top-level code may only use what the same
  or an earlier file defines (wrap later ones: `() => f()`), and names must be
  unique across all files; `tests/test_frontend_names.py` checks both.
- Works on an iPad: touch targets of at least 44 px on touch screens, no
  hover-only features, both orientations.
- Factions use display names in the UI and in prompts, not ids.
- Space Marine chapters and players' own armies: see `factions.py` (collection
  and meta per army, rules from the base, units from Adeptus Astartes).

## Running things

- `make test` runs the suite (no LLM or network needed; LLMs are faked).
- `make e2e` runs browser tests (headless Chromium, installed into `.venv/`);
  run it after UI changes, and look at the screenshots in `e2e-results/`.
- `make screenshots` retakes the pictures in `docs/images/` for
  `docs/manual.md` from a demo collection; do it when the UI changes visibly,
  and keep the manual in step. Datasheet profiles are hidden in them (no rules
  texts in the repo).
- `make eval` checks a change with the real model over several armies and
  writes a summary table to `eval-results/`. Compare before and after.
- `make dev` runs the app with auto-reload; `make image` / `make container` for
  Docker or Podman.
- Real LLM runs are slow and may block someone's GPU: don't start long
  evaluation runs without asking.
