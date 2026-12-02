# Notes for AI coding agents (and human contributors)

Vibehammer 50.000 is a free, self-hosted Warhammer 40,000 collection tracker and
"bring your own AI" army list builder. Read `README.md` for what it does and how
it runs; this file holds the rules for working on it.

## Commits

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
- Positive hobby language: unbuilt and unpainted models are the **"Pile of
  Opportunity"**, never the "Pile of Shame".
- Works on an iPad: touch targets of at least 44 px on touch screens, no
  hover-only features, both orientations.
- Factions use display names in the UI and in prompts, not ids.
- Space Marine chapters and players' own armies: see `factions.py` (collection
  and meta per army, rules from the base, units from Adeptus Astartes).

## Running things

- `make test` runs the suite (no LLM or network needed; LLMs are faked).
- `make dev` runs the app with auto-reload; `make image` / `make container` for
  Docker or Podman.
- Real LLM runs are slow and may block someone's GPU: don't start long
  evaluation runs without asking.
