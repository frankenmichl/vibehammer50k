import json
import os
import tempfile
import threading
from pathlib import Path

# FastAPI runs sync endpoints in a thread pool, so read-modify-write cycles on
# the JSON files must be serialised or concurrent saves overwrite each other.
json_lock = threading.RLock()


def read_json(path: Path, default):
    if not path.exists():
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json_atomic(path: Path, data) -> None:
    """Write to a temp file next to the target and rename, so a crash never
    leaves a half-written file behind."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
