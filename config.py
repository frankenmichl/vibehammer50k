from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "wh40k.db"
INVENTORY_PATH = BASE_DIR / "inventory.json"
META_PATH = BASE_DIR / "meta_guides.json"
STATIC_DIR = BASE_DIR / "static"

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "qwen3.6:35b"
DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"
DEFAULT_OPENAI_URL = "https://api.openai.com/v1"
