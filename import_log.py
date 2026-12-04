"""A log of shared lists the import didn't fully understand.

Unknown terms (a detachment name in another language, a new section heading,
a format no reader knows) are recorded with the original text, so a player can
report them (⚙️ Data → Import problems → GitHub issue) and the term can be
added to gw_languages.json or the import. The log stays in the data directory
and is never sent anywhere by the app.
"""
import json
import subprocess
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from storage import json_lock

KEPT = 200
ISSUES_URL = "https://github.com/frankenmichl/vibehammer50k/issues/new"


def log_path() -> Path:
    import inventory
    return Path(inventory.INVENTORY_PATH).parent / "import-problems.jsonl"


@lru_cache(maxsize=1)
def app_version() -> str:
    """The app's version: set at build time in a container image
    (VIBEHAMMER_VERSION), else the git commit of a checkout."""
    import os
    if os.environ.get("VIBEHAMMER_VERSION"):
        return os.environ["VIBEHAMMER_VERSION"]
    try:
        out = subprocess.run(["git", "describe", "--tags", "--always", "--dirty"], cwd=Path(__file__).parent,
                             capture_output=True, text=True, timeout=3)
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def rules_version() -> str:
    import importlib.metadata
    try:
        return importlib.metadata.version("wh40kdc")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def record(text: str, parsed: dict) -> dict | None:
    """Log an import with problems; returns the entry (None if all was understood)."""
    problems = parsed.get("problems") or []
    if not problems:
        return None
    entry = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "app": app_version(),
        "rules": rules_version(),
        "language": parsed.get("language"),
        "format": parsed.get("format"),
        "problems": problems,
        "text": text,
    }
    with json_lock:
        entries = read_all()
        entries.append(entry)
        path = log_path()
        path.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries[-KEPT:]),
                        encoding="utf-8")
    return entry


def read_all() -> list[dict]:
    path = log_path()
    if not path.exists():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue  # a damaged line shouldn't hide the rest
    return entries


def clear() -> None:
    with json_lock:
        log_path().unlink(missing_ok=True)


def issue_text(entries: list[dict]) -> tuple[str, str]:
    """Title and body for a GitHub issue (without the list texts; the log file has those)."""
    terms = []
    for e in entries:
        for p in e.get("problems", []):
            item = f'{p["kind"]}: "{p["text"]}"'
            if item not in terms:
                terms.append(item)
    languages = sorted({e.get("language") or "unknown" for e in entries})
    title = f"Import: {len(terms)} unknown term{'s' if len(terms) != 1 else ''} ({', '.join(languages)})"
    body = "\n".join([
        "The list import didn't understand these terms:",
        "",
        *[f"- {t}" for t in terms[:40]],
        "",
        f"App: {entries[-1].get('app')}, rules data: {entries[-1].get('rules')}, language: {', '.join(languages)}",
        "",
        "**Please attach the log** (⚙️ Settings → Import problems → Download log): it contains the original "
        "list text, which is needed to add the terms. Check it first if you'd rather not share a list.",
    ])
    return title, body
