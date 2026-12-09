PYTHON ?= python3
VENV   := .venv
BIN    := $(VENV)/bin
STAMP  := $(VENV)/.installed
DEV_STAMP := $(VENV)/.installed-dev
E2E_STAMP := $(VENV)/.installed-e2e
# Playwright's browser lives inside .venv, not in ~/.cache.
export PLAYWRIGHT_BROWSERS_PATH := $(CURDIR)/$(VENV)/ms-playwright

# Listen on this machine's address in 192.168.1.0/24 (falls back to localhost).
# Override with e.g. `make run BIND=127.0.0.1 PORT=8080`.
LAN_PREFIX ?= 192.168.1.
BIND ?= $(or $(shell ip -4 -o addr show 2>/dev/null | awk '{sub(/\/.*/, "", $$4); print $$4}' | grep -F -m1 '$(LAN_PREFIX)'),127.0.0.1)
PORT ?= 8000

.PHONY: help install install-dev install-e2e db run dev desktop desktop-headless test e2e screenshots eval context clean distclean image container update backup

help:
	@echo "make install    create .venv and install requirements"
	@echo "make test       run the test suite (installs pytest on first use)"
	@echo "make e2e        browser tests with a headless Chromium (installs it into .venv on first use)"
	@echo "make screenshots  pictures for docs/manual.md from a demo collection"
	@echo "make context MODEL=…  how much context fits on the GPU (for OLLAMA_NUM_CTX)"
	@echo "make eval       build lists for several armies with the real model (slow; see eval.py)"
	@echo "make db         build wh40k.db from the wh40kdc dataset"
	@echo "make run        start the app on http://$(BIND):$(PORT)"
	@echo "make desktop    run the app in a native window (pywebview; builds the rules db on first start)"
	@echo "make desktop-headless  serve the app without a window (for CI and servers)"
	@echo "make dev        same as run, restarts on code changes"
	@echo "make clean      remove .venv and caches"
	@echo "make distclean  clean + remove wh40k.db"
	@echo "make update     update the rules data (wh40kdc) and rebuild wh40k.db"
	@echo "make backup     write vibehammer-backup-<date>.json (collection, notebooks, meta edits)"
	@echo "make image      build the container image (docker or podman)"
	@echo "make container  start the published image with compose (see compose.yaml)"

install: $(STAMP)

# Re-run pip whenever requirements.txt changes.
$(STAMP): requirements.txt
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -r requirements.txt
	touch $(STAMP)

install-dev: $(DEV_STAMP)

$(DEV_STAMP): $(STAMP) requirements-dev.txt
	$(BIN)/pip install -r requirements-dev.txt
	touch $(DEV_STAMP)

test: $(DEV_STAMP)
	$(BIN)/python -m pytest $(ARGS)

install-e2e: $(E2E_STAMP)

# Emoji for screenshots: Noto Color Emoji (SIL Open Font License), only for the
# test browser via its own fontconfig file; nothing is installed system-wide.
EMOJI_FONT_URL := https://github.com/google/fonts/raw/main/ofl/notocoloremoji/NotoColorEmoji-Regular.ttf
export FONTCONFIG_FILE := $(CURDIR)/$(VENV)/fonts/fonts.conf

$(E2E_STAMP): $(DEV_STAMP) requirements-e2e.txt
	$(BIN)/pip install -r requirements-e2e.txt
	$(BIN)/playwright install chromium
	mkdir -p $(VENV)/fonts
	curl -fsSL -o $(VENV)/fonts/NotoColorEmoji.ttf $(EMOJI_FONT_URL)
	printf '<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "fonts.dtd">\n<fontconfig>\n  <include ignore_missing="yes">/etc/fonts/fonts.conf</include>\n  <dir>%s</dir>\n</fontconfig>\n' "$(CURDIR)/$(VENV)/fonts" > $(VENV)/fonts/fonts.conf
	touch $(E2E_STAMP)

# Browser tests: start the app on a copy of the test data and click through it.
e2e: $(E2E_STAMP) wh40k.db
	$(BIN)/python -m pytest e2e $(ARGS)

# How much context fits for a model on this machine's GPU (loads it a few times).
# E.g. make context MODEL=qwen3.6:35b
context: $(STAMP)
	$(BIN)/python context_size.py $(if $(MODEL),--model $(MODEL)) $(ARGS)

# Pictures for docs/manual.md, taken from a demo collection (no rules texts).
screenshots: $(E2E_STAMP) wh40k.db
	MANUAL_SCREENSHOTS=1 $(BIN)/python -m pytest e2e/test_manual.py $(ARGS)

# Real model runs, one army after another; results in eval-results/ (git-ignored).
# E.g. make eval ARGS="--armies blood-angels space-wolves"
eval: $(STAMP) wh40k.db
	$(BIN)/python eval.py $(ARGS)

wh40k.db: $(STAMP) build_db.py
	$(BIN)/python build_db.py

db: wh40k.db

desktop: $(STAMP)
	$(BIN)/pip install -r requirements-desktop.txt
	$(BIN)/python desktop.py

desktop-headless: $(STAMP)
	$(BIN)/python desktop.py --headless

run: $(STAMP) wh40k.db
	$(BIN)/uvicorn app:app --host $(BIND) --port $(PORT)

dev: $(STAMP) wh40k.db
	$(BIN)/uvicorn app:app --host $(BIND) --port $(PORT) --reload

clean:
	rm -rf $(VENV) __pycache__ tests/__pycache__ .pytest_cache

distclean: clean
	rm -f wh40k.db

# Container: uses docker if available, else podman.
ENGINE ?= $(shell command -v docker >/dev/null 2>&1 && echo docker || echo podman)

image:
	$(ENGINE) build -t vibehammer .

container:
	$(ENGINE) compose up -d

# New points, detachments and rules: upgrade the data package and rebuild the
# database. Restart the app afterwards (make dev restarts on its own only for
# changes to the app's code).
update: $(STAMP)
	$(BIN)/pip install --upgrade wh40kdc
	rm -f wh40k.db
	$(MAKE) db
	@echo "Rules data updated. Restart the app to use it."

backup: $(STAMP)
	$(BIN)/python backup.py export -o vibehammer-backup-$$(date +%F).json
