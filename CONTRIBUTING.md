# Contributing to Vibehammer 50.000

Thanks for helping! Vibehammer is a free hobby project and improves bit by bit.
Many contributions need no code at all.

## Without writing code

**Report a bug or an idea.** [Open an issue](https://github.com/frankenmichl/vibehammer50k/issues/new/choose).
For a bug, say what you did, what you expected and what happened instead, and
which version you run (the image tag, e.g. `0.2.1`, or `git describe` in a
checkout) and which AI model, if it's about the list builder. A screenshot
helps a lot.

**A shared list that wasn't read correctly** (e.g. from the GW app in another
language): open ⚙️ Settings → *Import problems*. The *Report on GitHub* button
opens a pre-filled issue; please attach the downloaded log, which holds the
original list text the terms come from. Check it first if you'd rather not
share a list.

**Share a game pack** for another game (🎲 Games → ⬇ Export) or a **meta
briefing** (⚙️ Settings → 📊 Meta briefing → ⬇ Export): attach the file to an
issue or share it wherever your group meets. Packs hold names, sections, squad
sizes, points and statistics, never rules texts; please keep it that way.
Briefings for Space Marine chapters are especially welcome: the app has
statistics only for Space Marines in general so far (#4).

**Try the AI list builder with your model** and tell us how it went: `make eval`
(see below) writes a table you can paste into an issue.

## Working on the code

You need Python 3.11 or newer, `git` and `make`.

```sh
git clone https://github.com/frankenmichl/vibehammer50k.git
cd vibehammer50k
make dev        # the app with auto-reload on http://<this machine>:8000
make test       # the test suite: fast, no AI or network needed
make e2e        # browser tests (installs Playwright and Chromium into .venv on first use)
```

`README.md` explains how the app works and what each file is for;
[`AGENTS.md`](AGENTS.md) holds the project's rules, for people and for AI
coding assistants alike. The most important ones:

- **No rules texts, ever.** Rules data comes from the `wh40kdc` package and is
  built locally; nothing from Games Workshop's rules goes into the repository,
  test fixtures, screenshots, game packs or meta packs. Test fixtures made from
  real lists are stripped to names, points and structure.
- **Translations only from real exports.** New terms for `gw_languages.json`
  come from actual GW app exports (an import-problem log), never from guesses.
  Each new sample becomes a test fixture (names and points only).
- **Player data stays the player's.** Anything new that stores player data goes
  into backups (`backup.py`); API keys never do.
- **iPad first.** Touch targets of at least 44 px, nothing that only works on
  hover, both orientations. `make e2e` takes screenshots at iPad and phone size
  in `e2e-results/`.
- **Positive hobby language:** unbuilt and unpainted models are the *Pile of
  Opportunity*.

### Changes to the AI list builder

A local model is slow and varies a lot from run to run, so check prompt or
repair changes with real runs, before and after:

```sh
make eval                                   # eight armies, one after another
make eval ARGS="--armies necrons orks"      # or just a few
```

It writes a table to `eval-results/` (legal lists, points the model reached on
its own, points the app added, attempts, time, share of meta units). Run it
twice: single runs vary by about ±100 points. Real runs keep a GPU busy for a
while; don't start them on someone else's machine without asking.

### Pull requests

Changes go in through pull requests into `master`, also the maintainer's: work
on a branch, push it, open a pull request. GitHub runs the tests on it.

- One topic per pull request, and per commit where practical; link the issue
  it closes ("Closes #3").
- Commit messages: a short subject, then a body that explains *why*.
- `make test` passes; for changes to the interface, `make e2e` too, and if the
  look changes, `make screenshots` refreshes the pictures in the manual.
- New behaviour comes with a test; a fixed bug with a test that would have
  caught it.
- No AI attribution lines in commits or pull requests (`Co-Authored-By:` an AI,
  "Generated with", session links); you're the author of what you submit.

## License

Vibehammer is licensed under the GNU Affero General Public License, version 3
or (at your option) any later version. By contributing, you agree that your
contribution is licensed the same way.
