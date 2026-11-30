PYTHON ?= python3
VENV   := .venv
BIN    := $(VENV)/bin
STAMP  := $(VENV)/.installed

# Listen on this machine's address in 192.168.1.0/24 (falls back to localhost).
# Override with e.g. `make run BIND=127.0.0.1 PORT=8080`.
LAN_PREFIX ?= 192.168.1.
BIND ?= $(or $(shell ip -4 -o addr show 2>/dev/null | awk '{sub(/\/.*/, "", $$4); print $$4}' | grep -F -m1 '$(LAN_PREFIX)'),127.0.0.1)
PORT ?= 8000

.PHONY: help install db run dev clean distclean

help:
	@echo "make install    create .venv and install requirements"
	@echo "make db         build wh40k.db from the wh40kdc dataset"
	@echo "make run        start the app on http://$(BIND):$(PORT)"
	@echo "make dev        same as run, restarts on code changes"
	@echo "make clean      remove .venv and caches"
	@echo "make distclean  clean + remove wh40k.db"

install: $(STAMP)

# Re-run pip whenever requirements.txt changes.
$(STAMP): requirements.txt
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -r requirements.txt
	touch $(STAMP)

wh40k.db: $(STAMP) build_db.py
	$(BIN)/python build_db.py

db: wh40k.db

run: $(STAMP) wh40k.db
	$(BIN)/uvicorn app:app --host $(BIND) --port $(PORT)

dev: $(STAMP) wh40k.db
	$(BIN)/uvicorn app:app --host $(BIND) --port $(PORT) --reload

clean:
	rm -rf $(VENV) __pycache__

distclean: clean
	rm -f wh40k.db
