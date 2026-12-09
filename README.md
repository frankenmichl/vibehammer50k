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

## Installation

Three ways, all ending at `http://<this machine>:8000`. Ready-made container
images are published for every release, for amd64 and aarch64 (64-bit ARM such
as a Raspberry Pi); the first start takes a minute to build the rules database.
The image itself contains no rules data.

Your data (collection, notebooks, lists, game packs, edited meta briefing, rules
database) lives in a volume or folder of its own and survives updates.

### With Podman

```sh
podman run -d --name vibehammer -p 8000:8000 -v vibehammer-data:/data \
  -e OLLAMA_URL=http://192.168.1.50:11434 \
  ghcr.io/frankenmichl/vibehammer50k:latest
```

Runs rootless as your own user. To start it with the machine and keep it up to
date, run it as a systemd service with **Quadlet** (Podman 4.4 or newer):
[`contrib/vibehammer.container`](contrib/vibehammer.container) is ready to use.

```sh
mkdir -p ~/.config/containers/systemd
curl -o ~/.config/containers/systemd/vibehammer.container \
  https://raw.githubusercontent.com/frankenmichl/vibehammer50k/master/contrib/vibehammer.container
# edit OLLAMA_URL (and the other settings) in that file, then:
systemctl --user daemon-reload
systemctl --user start vibehammer
loginctl enable-linger $USER          # keep it running when you're logged out
```

Updates: `podman auto-update` pulls a newer image and restarts the service
(the file sets `AutoUpdate=registry`); `systemctl --user enable --now
podman-auto-update.timer` does that daily. For a system-wide service, put the
file into `/etc/containers/systemd/` and use `systemctl` without `--user`.

`podman compose` with the `compose.yaml` below works too (it needs
`podman-compose` or `docker-compose` installed).

### With Docker

```sh
docker run -d --name vibehammer -p 8000:8000 -v vibehammer-data:/data \
  -e OLLAMA_URL=http://192.168.1.50:11434 \
  ghcr.io/frankenmichl/vibehammer50k:latest
```

Or with compose: [`compose.yaml`](compose.yaml) has everything set up, with a
comment for every setting.

```sh
curl -O https://raw.githubusercontent.com/frankenmichl/vibehammer50k/master/compose.yaml
docker compose up -d
```

Updates: `docker compose pull && docker compose up -d` (without compose:
`docker pull` the image, `docker rm -f vibehammer`, and the `docker run` line
again).

### Manually, without containers

Needs Python 3.11 or newer, `git` and `make`.

```sh
git clone https://github.com/frankenmichl/vibehammer50k.git
cd vibehammer50k
make run        # installs into .venv, builds the rules database, starts on port 8000
```

`make run` listens on this machine's address in `192.168.1.0/24` (else
localhost); `make run BIND=0.0.0.0 PORT=8080` picks another. Your data goes into
the checkout itself unless `VIBEHAMMER_DATA` points elsewhere.

To start it with the machine, [`contrib/vibehammer.service`](contrib/vibehammer.service)
is a systemd user service for a checkout in `~/vibehammer50k`:

```sh
make install db                                  # once, in the checkout
mkdir -p ~/.config/systemd/user
cp contrib/vibehammer.service ~/.config/systemd/user/
# set OLLAMA_URL (and adjust the paths if the checkout is elsewhere), then:
systemctl --user daemon-reload
systemctl --user enable --now vibehammer
loginctl enable-linger $USER
```

Updates: `git pull && make update`, then `systemctl --user restart vibehammer`
(or restart `make run`).

### Desktop app

The app can run as a native window (Linux and macOS; Windows if someone cares
enough) instead of in a browser:

```sh
make desktop
```

This starts the web app on localhost, then opens a [pywebview](https://pywebview.flowrl.com/)
window on it. The rules database is built on first start (into the data
directory: `~/Library/Application Support/vibehammer50k` on macOS,
`~/.local/share/vibehammer50k` on Linux, `%APPDATA%/vibehammer50k` on Windows;
`VIBEHAMMER_DATA` overrides it). Closing the window stops the app.

In CI or on a server (no display), serve the app without opening a window:

```sh
make desktop-headless
```

This runs `python desktop.py --headless` (or set `VIBEHAMMER_HEADLESS=1`): no
pywebview needed, nothing blocks, Ctrl+C stops the app. Do not run the GUI
mode in CI — it hangs the build.

To build a portable desktop app, use PyInstaller with `desktop.spec`:

```sh
.venv/bin/pip install pyinstaller
.venv/bin/pyinstaller desktop.spec
```

It produces `dist/Vibehammer50k/` for the platform it was built on (build
per-OS). The spec is a starting point, not a tested release artifact.

### On a Raspberry Pi

The container commands above work as they are: Docker and Podman pick the
aarch64 image on their own. It needs a 64-bit OS (the default Raspberry Pi OS on
a Pi 4 or 5; also available for the Pi 3). The app itself is light, but a Pi
can't run a local AI model for the list builder: point `OLLAMA_URL` at Ollama on
a machine with a strong graphics card, or use Claude or another API.

### Building the image yourself

`make image` (or `docker build -t vibehammer .` / `podman build -t vibehammer .`)
builds it from a checkout. Releases are built and published by
`.github/workflows/container.yml` when a version tag is pushed
(`git tag v0.2.0 && git push origin v0.2.0`), after the tests pass.

### Configuration

Set these with `-e` (`docker run`/`podman run`), in `compose.yaml`, as
`Environment=` lines in the Quadlet or systemd file, or in your shell for
`make run`:

| Variable | Default | Meaning |
|---|---|---|
| `OLLAMA_URL` | `http://host.docker.internal:11434` in compose | Your Ollama server |
| `OLLAMA_MODEL` | `qwen3.6:35b` | Model preselected in ⚙️ Settings → AI model |
| `OLLAMA_NUM_CTX` | `24576` | The local model's context window in tokens. Bigger lets more of a big army's datasheets into the prompt but needs more GPU memory: see [Context size](#context-size-how-much-the-model-can-read) for how to find out what fits. |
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

- Container: pull the new image (see [Installation](#installation): `podman
  auto-update`, `docker compose pull && docker compose up -d`…). An image holds
  the rules data that was current when it was built; the database is rebuilt
  from it on start. New points between releases arrive with the next image.
- Manually: `git pull && make update`, then restart the app.

## Lists from other apps and languages

Opponent lists can be pasted as text: the GW app's export (English and German
so far), New Recruit, ListForge and more. The GW app in other languages exports
the same layout with translated labels; the translations live in
`gw_languages.json`.

When a list contains terms the app doesn't know (a new language, a translated
detachment name), they are logged in ⚙️ Settings → *Import problems*, from where you
can open a pre-filled GitHub issue and attach the log. Adding a language or a
missing term is a few lines in `gw_languages.json`; pull requests welcome (see
[CONTRIBUTING.md](CONTRIBUTING.md)).

## Entering a list in the GW app

Open a list and tap **📱 For the GW app**. The checklist follows the app's own
export: the army (detachments, Force Disposition, battle size) first, then
attached units (Leader, Support, then the unit they join), characters,
battleline and the rest, each unit with its models and wargear. Ticks are
remembered per list, so switching between the apps on an iPad loses nothing.
A test checks the layout line by line against a real export from the app.

## LLM providers

Pick the provider in ⚙️ Settings → 🤖 AI model (saved per browser; the builder
shows which one is in use):

| Provider | Setup |
|---|---|
| Ollama (default) | Enter the server URL; models are listed from the server. |
| Claude | Start the app with `ANTHROPIC_API_KEY` set, e.g. `ANTHROPIC_API_KEY=sk-ant-... make run`. Defaults to `claude-opus-5-5`; "Think harder" raises the effort from medium to high. |
| OpenAI-compatible | Enter the base URL (e.g. `https://api.openai.com/v1`, OpenRouter, llama.cpp, LM Studio). `OPENAI_API_KEY` is sent only to `OPENAI_BASE_URL`. |

API keys stay on the server and are never sent to the browser.

### Choosing a local model

The list builder needs a model that follows long instructions and returns clean
JSON; it is developed and tested with **`qwen3.6:35b`** (about 23 GB). As a rule
of thumb, a model needs its download size plus room for its context (below) in
GPU memory; if part of it spills over to the CPU, it gets many times slower.
⚙️ Settings lists the models installed in Ollama with their parameter count and
size; install more on the Ollama machine with `ollama pull <name>`, then ↻.

How models did with the list builder (`make eval`, two runs over eight armies
each, 2000 points, on a laptop GPU, December 2026):

| Model | Legal lists | Points the model reached itself | Time per list | Share of proven meta units |
|---|---|---|---|---|
| **`qwen3.6:35b`** (default) | 16 of 16 | ~1950 | **~1 min** | 55% |
| `gemma4:26b` | 16 of 16 | ~1950 | **~1.5 min** | 40% |
| `qwen3-coder:30b` | 15 of 16 | ~2000 | ~4.5 min | **68%** |
| `qwen3.8:27b` | 16 of 16 | ~1970 | ~5 min | 52% |
| `gpt-oss:20b` | 0 of 16 | – | – | – |

- **`qwen3.6:35b`** is the best all-rounder: fast, reliable, solid unit choice.
- **`gemma4:26b`** is as fast and gets the points right most often, but leans
  less on proven meta units: more its own ideas, fine for casual games.
- **`qwen3-coder:30b`** builds the most meta-heavy lists, at four times the time.
- **`gpt-oss:20b`** doesn't work with the app yet: it can't turn its thinking
  off and spends the whole answer on it, so nothing comes back.

Mixture-of-experts models (only a few billion parameters active per word, e.g.
`qwen3.6:35b`, `gemma4:26b`) are much faster than dense models of the same size.
"Thinking" models reason before answering: often better, but several times
slower, and the thinking takes up context. `make eval` (see
[Tests](#tests)) compares models on your machine: legal lists, points, time and
how many units are proven meta picks.

### Context size: how much the model can read

The prompt holds the rules, your army's datasheets, the meta briefing and the
model's answer. With a local model all of it has to fit into the model's
**context window**: measured per model (below), else `OLLAMA_NUM_CTX` (default
24,576 tokens). If it doesn't
fit, Ollama quietly drops the start of the prompt, rules included; so the app
shortens the prompt to the window instead: for big armies (Space Marines, with
70+ datasheets), units that aren't your core, meta picks or in your collection
are then described without their profiles.

A bigger window lets everything in, but needs GPU memory: the model keeps a
cache for every token of context. How much depends on the model, a lot: about
22 KB per token for `qwen3.6:35b` (only every 4th layer keeps a cache), 96 KB for
`qwen3-coder:30b`. What fits depends on your graphics card, so find out on the
machine that runs Ollama:

```sh
make context MODEL=qwen3.6:35b                            # from a checkout
docker exec vibehammer python context_size.py --model qwen3.6:35b   # or podman exec
```

It prints the estimate, then fills the context for real at growing sizes and
compares how fast the model reads it with a short prompt: reading slows down
with length anyway (to about half at 60k tokens), but if the model no longer
fits on the GPU it collapses to a fraction. It ends with the largest
context that still fits and **stores it for that model**: from then on the app
uses it whenever that model builds a list (no restart; ⚙️ Settings shows it next
to the model, e.g. *64k context (measured)*; `--no-save` only prints it). Models
nobody measured use `OLLAMA_NUM_CTX`. Measuring takes several minutes and keeps
the GPU busy, so don't run it while someone else uses that Ollama.

Bigger isn't free: a long prompt takes time to read (on a laptop GPU, about
four minutes for 60k tokens). The app only sends what the army needs, so a
bigger window mostly adds the full profiles of big armies, some seconds per
attempt. Check afterwards with `make eval` that lists didn't get worse (very long
prompts can confuse some models).

On the Ollama machine, `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0`
roughly halve the memory per token of context, with hardly any loss in quality.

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
| `desktop.py` | Desktop launcher: starts the app and opens a native window |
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
| `static/` | Frontend: `index.html`, `styles.css`, the scripts in `static/js/` (loaded in order) |

## Known limitations

- The LLM writes wargear as text; the app reads it into a legal loadout and
  falls back to the standard one when it can't. Choosing the best wargear is
  left to you (the list editor shows what each unit can take).
- With a local model, big armies (Space Marines) leave less room in the
  prompt: units that aren't core, meta or in your collection are described
  without their profiles. A bigger `OLLAMA_NUM_CTX` lets more of them in.

## Contributing

Bug reports, ideas, translations, game packs and code are all welcome:
[CONTRIBUTING.md](CONTRIBUTING.md) explains how.

## License

Vibehammer 50.000 is free software: you can redistribute it and/or modify it
under the terms of the GNU Affero General Public License as published by the
Free Software Foundation, either version 3 of the License, or (at your option)
any later version (`AGPL-3.0-or-later`, see [LICENSE](LICENSE)). It is
distributed in the hope that it will be useful, but without any warranty.

It is an unofficial fan project, not affiliated with or endorsed by Games
Workshop. Warhammer 40,000, The Horus Heresy and all related names are
trademarks of Games Workshop Limited. The app ships no rules texts: rules data
comes from the `wh40kdc` package at install time, and game packs for other
games are made by players.
