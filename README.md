# Vibehammer 50.000

A local web app for Warhammer 40,000 (11th edition) players:

- **Army Inventory** – track, per unit, how many models are battle ready, built
  or still on the sprue, plus magnetized/static wargear and notes
  (stored in `inventory.json`).
- **AI List Builder** – an LLM builds an army list: a local model via
  [Ollama](https://ollama.com), Claude via the Anthropic API, or any
  OpenAI-compatible API. It builds the list from your collection against a chosen opponent. Python checks every
  answer (points, squad sizes, detachments, enhancements, leaders, warlord,
  stock) using the rules data from [`wh40kdc`](https://pypi.org/project/wh40kdc/)
  and sends errors back to the model until the list is legal. You also get a
  checklist of what to paint, build or buy.

## Setup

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
| OpenAI-compatible | Enter the base URL (e.g. `https://api.openai.com/v1`, OpenRouter, llama.cpp, LM Studio). `OPENAI_API_KEY` is sent if set. |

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

## Tests

```sh
make test                  # installs pytest on first use, then runs tests/
make test ARGS="-k api -x" # pass extra pytest arguments
```

The suite builds its own temporary database and uses temporary copies of
`inventory.json` / `meta_guides.json`, so your data is never touched. All LLM
backends are replaced by fakes that return canned replies, so no LLM or API key
is needed.

## Files

| File | Purpose |
|---|---|
| `app.py` | FastAPI routes |
| `build_db.py` | Imports wh40kdc into SQLite (`wh40k.db`) |
| `database.py` | Queries against `wh40k.db` |
| `inventory.py` / `meta.py` / `storage.py` | Collection and meta-briefing JSON files |
| `factions.py` | Faction names and Space Marine chapters (Astartes units, chapter detachments) |
| `list_builder.py` | Prompting the LLM and validating the returned roster |
| `llm.py` | Chat backends: Ollama, Claude (Anthropic API), OpenAI-compatible |
| `autofill.py` | Tops up a legal-but-short roster with the faction's most-taken units |
| `meta_guides.json` | Editable per-faction meta notes fed to the LLM |
| `static/` | Frontend |

## Known limitations

- Space Marine chapters share one collection: models entered under Blood
  Angels also count for Ultramarines and Adeptus Astartes. Separate
  collections for several Space Marine armies are not supported.
- Wargear is free text from the LLM; only "statically built" models are
  checked against the weapons you marked in the inventory.
- The browser sends the LLM server URL, and `OPENAI_API_KEY` is sent to that
  URL. Anyone who can open the app can therefore point it at their own server
  and receive the key. Don't set `OPENAI_API_KEY` until the URLs are configured
  on the server.
