# Vibehammer 50.000

A local web app for Warhammer 40,000 (11th edition) players:

- **Army Inventory** – track, per unit, how many models are battle ready, built
  or still on the sprue, plus magnetized/static wargear and notes
  (stored in `inventory.json`).
- **AI List Builder** – a local LLM via [Ollama](https://ollama.com) builds an
  army list from your collection against a chosen opponent. Python checks every
  answer (points, squad sizes, detachments, enhancements, leaders, warlord,
  stock) using the rules data from [`wh40kdc`](https://pypi.org/project/wh40kdc/)
  and sends errors back to the model until the list is legal. You also get a
  checklist of what to paint, build or buy.

## Setup

Needs Python 3.11+, `make`, and a running Ollama server for the list builder.

```sh
make install   # creates .venv and installs requirements.txt
make db        # builds wh40k.db from the wh40kdc dataset
make run       # http://127.0.0.1:8000
```

`make run` installs and builds the database on its own if needed. Rebuild the
database after upgrading `wh40kdc` with `make distclean db` (`distclean`
also removes `.venv`; `rm wh40k.db && make db` only rebuilds the data).

## Tests

```sh
make test                  # installs pytest on first use, then runs tests/
make test ARGS="-k api -x" # pass extra pytest arguments
```

The suite builds its own temporary database and uses temporary copies of
`inventory.json` / `meta_guides.json`, so your data is never touched. Ollama is
replaced by a fake that returns canned replies, so no LLM is needed.

## Files

| File | Purpose |
|---|---|
| `app.py` | FastAPI routes |
| `build_db.py` | Imports wh40kdc into SQLite (`wh40k.db`) |
| `database.py` | Queries against `wh40k.db` |
| `inventory.py` / `meta.py` / `storage.py` | Collection and meta-briefing JSON files |
| `list_builder.py` | Prompting Ollama and validating the returned roster |
| `autofill.py` | Tops up a legal-but-short roster with the faction's most-taken units |
| `meta_guides.json` | Editable per-faction meta notes fed to the LLM |
| `static/` | Frontend |

## Known limitations

- Space Marine chapters (Blood Angels, Ultramarines, …) are not selectable as
  separate factions yet; their units live under `adeptus-astartes`.
- Wargear is free text from the LLM; only "statically built" models are
  checked against the weapons you marked in the inventory.
