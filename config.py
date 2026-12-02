"""Paths and defaults. Everything can be set with environment variables, which is
how the container is configured (see README, "Running in a container")."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

# Where the player's data lives: collection, edited meta briefing, rules database.
# Defaults to the project folder; the container uses a volume at /data.
DATA_DIR = Path(os.environ.get("VIBEHAMMER_DATA") or BASE_DIR)
DB_PATH = DATA_DIR / "wh40k.db"
INVENTORY_PATH = DATA_DIR / "inventory.json"
META_PATH = DATA_DIR / "meta_guides.json"
# The meta briefing shipped with the app; used until the player saves their own.
DEFAULT_META_PATH = BASE_DIR / "meta_guides.json"

DEFAULT_OLLAMA_URL = os.environ.get("OLLAMA_URL") or "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL") or "qwen3.6:35b"
DEFAULT_CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL") or "claude-opus-5-5"
# OPENAI_API_KEY is only ever sent to this address, never to a URL typed in the browser.
DEFAULT_OPENAI_URL = (os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
# With this set, the server ignores LLM server URLs from the browser and only
# talks to the configured ones (recommended when others can reach the app).
LOCK_LLM_URLS = os.environ.get("VIBEHAMMER_LOCK_LLM_URLS", "").lower() in ("1", "true", "yes")
