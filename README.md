# Vibehammer 50.000

A local web app for Warhammer 40,000 (11th edition) players. **New here? The
[manual](docs/manual.md) shows everything with pictures.**

- **Inventory** – track, per unit, how many models are battle ready, built
  or still on the sprue, plus magnetized/static wargear and notes
  (stored in `inventory.json`).
- **AI Builder** – an LLM builds an army list: a local model via
  [Ollama](https://ollama.com), Claude via the Anthropic API, or any
  OpenAI-compatible API. It builds the list from your collection against a chosen opponent. Python checks every
  answer (points, squad sizes, detachments, enhancements, leaders, warlord,
  stock) using the rules data from [`wh40kdc`](https://pypi.org/project/wh40kdc/)
  and sends errors back to the model until the list is legal. You also get a
  checklist of what to paint, build or buy.
- **List editor** – change any list or build one by hand, without an AI: squad
  sizes in points steps, leaders, warlord, enhancements and wargear (steppers
  and whole-unit switches within what the datasheet allows), checked as you go.
- **📱 For the GW app** – the official app can't import lists, so every list
  can be shown the way the app lays it out (same sections, same order, English
  or German labels) as a checklist to tick off while typing it in there, or
  copied as text in the app's export format.
- **Other games (preview)** – collect armies of any game (Horus Heresy, Kill
  Team…) and build their lists, with game packs you make or import: names,
  sections, squad sizes, wargear and points, no rules texts. Switch it on in
  ⚙️ Settings. Still in progress: the pack format may change.

Lists, the unit picker and the inventory all use the app's order: characters,
battleline, dedicated transports, fortifications, other datasheets,
alphabetical within each.

## Running in a container (Docker or Podman)

The easiest way: anything that runs Docker or Podman can run the app. Ready-made
images (amd64 and arm64, e.g. a Raspberry Pi) are published for every release:

```sh
docker run -d --name vibehammer -p 8000:8000 -v vibehammer-data:/data \
  -e OLLAMA_URL=http://192.168.1.50:11434 \
  ghcr.io/frankenmichl/vibehammer50k:latest
```

(`podman run` works the same.) Then open `http://<this machine>:8000`. The first
start takes a minute to build the rules database; your data lives in the
`vibehammer-data` volume (collection, notebooks, lists, game packs, edited meta
briefing, rules database) and survives updates:

```sh
docker pull ghcr.io/frankenmichl/vibehammer50k:latest
docker rm -f vibehammer        # then the docker run line above again
```

The rules database is rebuilt automatically when the rules data changes. The
image itself contains no rules data. Pin a release instead of `latest` with
e.g. `:0.2.0`.

**On a Raspberry Pi** (or another ARM machine) the same command works: the
image exists for aarch64 too, and Docker or Podman pick it on their own. It
needs a 64-bit OS (the default Raspberry Pi OS on a Pi 4 or 5; also available
for the Pi 3). The app itself is light, but a Pi can't run a local AI model for
the list builder: point `OLLAMA_URL` at Ollama on a machine with a strong
graphics card, or use Claude or another API.

With compose, `compose.yaml` has everything set up (and comments for every
setting); it uses the published image:

```sh
curl -O https://raw.githubusercontent.com/frankenmichl/vibehammer50k/master/compose.yaml
docker compose up -d        # or: podman compose up -d / podman-compose up -d
docker compose pull && docker compose up -d     # to update
```

To build the image yourself from a checkout: `make image`, or
`docker build -t vibehammer .` (Podman: `podman build`). Releases are built and
published by `.github/workflows/container.yml` when a version tag is pushed
(`git tag v0.2.0 && git push origin v0.2.0`), after the tests pass.

### Configuration

Set these in `compose.yaml` (or with `-e`):

| Variable | Default | Meaning |
|---|---|---|
| `OLLAMA_URL` | `http://host.docker.internal:11434` in compose | Your Ollama server |
| `OLLAMA_MODEL` | `qwen3.6:35b` | Model preselected in the list builder |
| `OLLAMA_NUM_CTX` | `24576` | The local model's context window in tokens. Bigger lets more of a big army's datasheets into the prompt but needs more GPU memory. Setting `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0` **on the Ollama server** roughly halves that memory. |
| `ANTHROPIC_API_KEY` | – | Enables Claude |
| `CLAUDE_MODEL` | `claude-opus-5-5` | |
| `OPENAI_API_KEY` | – | Key for an OpenAI-compatible API; only ever sent to `OPENAI_BASE_URL` |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | |
| `VIBEHAMMER_LOCK_LLM_URLS` | off | `1`: ignore server URLs typed in the browser and only use the ones above. Recommended when other people can open the app. |
| `PORT` | `8000` | Port inside the container |

Bring your own AI: a local Ollama (free, needs a strong GPU for good lists),
Claude, or any OpenAI-compatible API (OpenRouter, LM Studio, llama.cpp...).

## Backups

Everything you enter (collection, own armies, stars, hobby notebooks, saved
lists, edits to the meta briefing) can be backed up; the rules database is rebuilt, not backed up. Backups never
contain API keys: those only live in the server's environment.

- **In the app:** ⚙️ Settings → *Download backup* / *Restore from file*. A restore
  keeps the state before it, so it can be undone.
- **Automatic snapshots:** the first change of each day keeps the previous state
  in `backups/` inside the data directory; the last 30 are kept and can be
  downloaded or restored in ⚙️ Settings.
- **Command line**, for cron or your server's backup system:

  ```sh
  # container
  docker exec vibehammer python backup.py export > vibehammer-$(date +%F).json
  # from source
  make backup                      # or: .venv/bin/python backup.py export -o file.json
  # restore / list snapshots
  python backup.py restore file.json
  python backup.py list
  ```

  Or over HTTP, from any machine that can reach the app:
  `curl -fsS http://server:8000/api/backup -o vibehammer-$(date +%F).json`

  Example crontab line (daily at 3:00, keep files in /srv/backups):
  `0 3 * * * docker exec vibehammer python backup.py export > /srv/backups/vibehammer-$(date +\%F).json`

- Backing up the whole `vibehammer-data` volume works too.

## Updating

New points and rules arrive as new versions of the `wh40kdc` data package; ⚙️ Settings
→ *Check for updates* tells you when one is out. Your data is never touched.

- Container: `git pull && docker compose build --pull --no-cache && docker compose up -d`
  (the rules database is rebuilt on start)
- From source: `git pull && make update`, then restart the app

## Lists from other apps and languages

Opponent lists can be pasted as text: the GW app's export (English and German
so far), New Recruit, ListForge and more. The GW app in other languages exports
the same layout with translated labels; the translations live in
`gw_languages.json`.

When a list contains terms the app doesn't know (a new language, a translated
detachment name), they are logged in ⚙️ Settings → *Import problems*, from where you
can open a pre-filled GitHub issue and attach the log. Adding a language or a
missing term is a few lines in `gw_languages.json`; pull requests welcome.

## Entering a list in the GW app

Open a list and tap **📱 For the GW app**. The checklist follows the app's own
export: the army (detachments, Force Disposition, battle size) first, then
attached units (Leader, Support, then the unit they join), characters,
battleline and the rest, each unit with its models and wargear. Ticks are
remembered per list, so switching between the apps on an iPad loses nothing.
A test checks the layout line by line against a real export from the app.

## Running from source

Needs Python 3.11+, `make`, and one LLM backend for the list builder.

```sh
make install   # creates .venv and installs requirements.txt
make db        # builds wh40k.db from the wh40kdc dataset
make run       # http://127.0.0.1:8000
```

`make run` installs and builds the database on its own if needed. Rebuild the
database after upgrading `wh40kdc` with `make distclean db` (`distclean`
also removes `.venv`; `rm wh40k.db && make db` only rebuilds the data).

## LLM providers

Pick the provider in the list builder:

| Provider | Setup |
|---|---|
| Ollama (default) | Enter the server URL; models are listed from the server. |
| Claude | Start the app with `ANTHROPIC_API_KEY` set, e.g. `ANTHROPIC_API_KEY=sk-ant-... make run`. Defaults to `claude-opus-5-5`; "Think harder" raises the effort from medium to high. |
| OpenAI-compatible | Enter the base URL (e.g. `https://api.openai.com/v1`, OpenRouter, llama.cpp, LM Studio). `OPENAI_API_KEY` is sent only to `OPENAI_BASE_URL`. |

API keys stay on the server and are never sent to the browser.

## Security

The app has **no login**: anyone who can reach it can edit the inventory and
start list generations (which cost money with Claude). Run it only on a
trusted network.

For extra protection (a password, HTTPS), put it behind a reverse proxy such as
Caddy or nginx with basic auth, e.g. with Caddy:

```
vibehammer.home.lan {
    basic_auth {
        friend $2a$14$...   # hash from `caddy hash-password`
    }
    reverse_proxy 127.0.0.1:8000
}
```

Serve it on its own host name or port, not under a sub-path: the frontend
uses absolute paths (`/api/...`, `/static/...`). When a proxy is in front,
start the app with `make run BIND=127.0.0.1` so it can't be reached past the proxy.
In a container, publish the port on localhost only (`127.0.0.1:8000:8000` in
`compose.yaml`) for the same effect.

When others can reach the app, also set `VIBEHAMMER_LOCK_LLM_URLS=1`: otherwise
anyone can make the server send requests to an address of their choice.

Other web pages can't change your data through your browser: every request
that changes something must carry an `X-Vibehammer: 1` header, which forms on
other sites can't send. Scripts and tools that call the API directly need to
send it too.

## Tests

```sh
make test                  # installs pytest on first use, then runs tests/
make test ARGS="-k api -x" # pass extra pytest arguments
```

The suite builds its own temporary database and uses temporary copies of
`inventory.json` / `meta_guides.json`, so your data is never touched. All LLM
backends are replaced by fakes that return canned replies, so no LLM or API key
is needed.

`make e2e` clicks through the app in a headless Chromium: tabs, a saved list
in the app's order, the 📱 checklist, wargear steppers and switches in the
editor, saving, the unit picker and inventory. It fails on any JavaScript error
or failed request and keeps screenshots in `e2e-results/`. Playwright and the
browser (about 150 MB) are installed into `.venv/` on first use.

To see how a change works with a real model, `make eval` builds lists for a mix
of armies, one after another, and writes a table (legal, points, attempts,
time, how much the model managed on its own and how much the app added) plus
every list to `eval-results/`. With a local model that takes a few minutes per
army and keeps the GPU busy.

```sh
make eval
make eval ARGS="--armies blood-angels space-wolves --points 1000"
```

## Files

| File | Purpose |
|---|---|
| `app.py` | FastAPI routes |
| `config.py` | Paths and defaults (environment variables) |
| `build_db.py` | Imports wh40kdc into SQLite (`wh40k.db`) |
| `database.py` | Queries against `wh40k.db` |
| `inventory.py` / `meta.py` / `storage.py` | Collection, notebooks, own armies and meta-briefing JSON files |
| `saved_lists.py` | Generated lists kept per army (history, ★ kept, names) |
| `backup.py` | Backups and daily snapshots; also a command line (`python backup.py --help`) |
| `factions.py` | Faction names, Space Marine chapters, own armies |
| `list_builder.py` | Building a list with the LLM: army context, attempts, repairs, autofill, explanation |
| `prompts.py` | What the LLM reads: prompt within the context budget, feedback after an illegal attempt |
| `roster_check.py` | Checking and pricing a list (shared by the AI builder and the list editor) |
| `wargear.py` | Wargear options and limits per unit; reads the LLM's wargear text into checked loadouts |
| `gw_export.py` | A list laid out like the GW app's export (📱 checklist and text) |
| `game_packs.py` | Game packs for other games: format, checks, import/export (no rules texts) |
| `eval.py` | `make eval`: real model runs over several armies, summarized |
| `repair.py` | Small app-side fixes for nearly legal lists (leaders, warlord, enhancements, overshoot) |
| `autofill.py` | Tops up a legal-but-short roster with the faction's most-taken units |
| `llm.py` | Chat backends: Ollama, Claude (Anthropic API), OpenAI-compatible |
| `list_import.py` | Reads shared lists: GW app text, New Recruit, ListForge… (opponent lists) |
| `gw_languages.json` | Labels of the GW app's export in other languages (German so far) |
| `import_log.py` | Logs terms the import didn't understand, for reporting |
| `meta_guides.json` | Per-faction meta notes fed to the LLM (shipped defaults) |
| `static/` | Frontend |

## Known limitations

- The LLM writes wargear as text; the app reads it into a legal loadout and
  falls back to the standard one when it can't. Choosing the best wargear is
  left to you (the list editor shows what each unit can take).
- With a local model, big armies (Space Marines) leave less room in the
  prompt: units that aren't core, meta or in your collection are described
  without their profiles. A bigger `OLLAMA_NUM_CTX` lets more of them in.
