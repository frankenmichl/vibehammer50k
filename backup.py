"""Backups of everything the player entered.

Three layers:
- a backup file to download and keep elsewhere (collection, own armies,
  stars, notebooks, edited meta briefing, saved lists), restorable from the app;
- automatic daily snapshots: the first change of a day keeps the previous
  state in <data>/backups/, the last SNAPSHOTS_KEPT per kind are kept;
- before every restore the current state is snapshotted, so a restore can
  be undone.

The rules database is not part of a backup: it is rebuilt from wh40kdc.
API keys are never part of a backup: they only live in the server's
environment (tests/test_backup.py guards this).
"""
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from storage import json_lock, read_json, write_json_atomic

APP_ID = "vibehammer50k"
BACKUP_FORMAT = 1
SNAPSHOTS_KEPT = 30
SNAPSHOT_NAME = re.compile(r"^(inventory|meta|lists)-\d{4}-\d{2}-\d{2}(-before-(restore|move)-\d{6})?\.json$")


class BackupError(ValueError):
    pass


def _paths() -> dict[str, Path]:
    # Looked up at call time, so tests (and the data directory) are respected.
    import inventory
    import meta
    import saved_lists
    return {"inventory": Path(inventory.INVENTORY_PATH), "meta": Path(meta.META_PATH),
            "lists": Path(saved_lists.LISTS_PATH)}


def backups_dir() -> Path:
    return _paths()["inventory"].parent / "backups"


def _prune(kind: str) -> None:
    daily = sorted(p for p in backups_dir().glob(f"{kind}-*.json") if "-before-" not in p.name)
    before = sorted(p for p in backups_dir().glob(f"{kind}-*-before-*.json"))
    for old in daily[:-SNAPSHOTS_KEPT] + before[:-SNAPSHOTS_KEPT]:
        old.unlink(missing_ok=True)


def snapshot_before_write(kind: str) -> None:
    """Called before a data file is overwritten: keep the day's first state."""
    path = _paths()[kind]
    if not path.exists():
        return
    target = backups_dir() / f"{kind}-{datetime.now():%Y-%m-%d}.json"
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, target)
    _prune(kind)


def snapshot_before(kind: str, reason: str) -> None:
    """Keep the current state right before a big change ("restore", "move")."""
    path = _paths()[kind]
    if path.exists():
        backups_dir().mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backups_dir() / f"{kind}-{datetime.now():%Y-%m-%d}-before-{reason}-{datetime.now():%H%M%S}.json")
        _prune(kind)


def _snapshot_before_restore(kind: str) -> None:
    snapshot_before(kind, "restore")


def export_backup() -> dict:
    paths = _paths()
    with json_lock:
        return {
            "app": APP_ID,
            "format": BACKUP_FORMAT,
            "created": datetime.now().isoformat(timespec="seconds"),
            "inventory": read_json(paths["inventory"], {"factions": {}}),
            # Only the player's own edits; the shipped briefing comes with the app.
            "meta_guides": read_json(paths["meta"], None),
            "saved_lists": read_json(paths["lists"], None),
        }


def _check_inventory(inv) -> None:
    if not isinstance(inv, dict) or not isinstance(inv.get("factions", {}), dict):
        raise BackupError("The backup's collection is damaged.")
    for f_id, entry in inv.get("factions", {}).items():
        if not isinstance(entry, dict) or not isinstance(entry.get("units", []), list):
            raise BackupError(f"The backup's collection for '{f_id}' is damaged.")
    if not isinstance(inv.get("custom_factions", {}), dict):
        raise BackupError("The backup's own armies are damaged.")


def summarize(inv: dict) -> dict:
    factions = inv.get("factions", {})
    return {
        "armies": sum(1 for e in factions.values() if e.get("units") or e.get("notebook")),
        "units": sum(len(e.get("units", [])) for e in factions.values()),
        "models": sum(sum(u.get("models", {}).values()) for e in factions.values() for u in e.get("units", [])),
        "own_armies": len(inv.get("custom_factions", {})),
        "notebooks": sum(1 for e in factions.values() if e.get("notebook")),
    }


def restore_backup(data) -> dict:
    """Replace the player's data with a backup file's (after snapshotting it)."""
    if not isinstance(data, dict) or data.get("app") != APP_ID:
        raise BackupError("That is not a Vibehammer backup file.")
    if not isinstance(data.get("format"), int) or data["format"] > BACKUP_FORMAT:
        raise BackupError("This backup was made by a newer version of the app. Update the app first.")
    inv = data.get("inventory")
    _check_inventory(inv)
    guides = data.get("meta_guides")
    if guides is not None and not isinstance(guides, dict):
        raise BackupError("The backup's meta briefing is damaged.")
    saved = data.get("saved_lists")  # not in backups made before lists were kept
    if saved is not None and not (isinstance(saved, dict) and isinstance(saved.get("lists"), list)):
        raise BackupError("The backup's saved lists are damaged.")
    paths = _paths()
    with json_lock:
        _snapshot_before_restore("inventory")
        write_json_atomic(paths["inventory"], inv)
        if guides is not None:
            _snapshot_before_restore("meta")
            write_json_atomic(paths["meta"], guides)
        if saved is not None:
            _snapshot_before_restore("lists")
            write_json_atomic(paths["lists"], saved)
    return {**summarize(inv), "lists": len(saved["lists"]) if saved else 0}


def list_snapshots() -> list[dict]:
    if not backups_dir().exists():
        return []
    out = []
    for p in backups_dir().iterdir():
        if SNAPSHOT_NAME.match(p.name):
            out.append({"name": p.name, "kind": p.name.split("-", 1)[0], "size": p.stat().st_size,
                        "before_restore": "before-restore" in p.name,
                        "before_move": "before-move" in p.name,
                        "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="minutes")})
    return sorted(out, key=lambda s: s["name"], reverse=True)


def snapshot_path(name: str) -> Path:
    """A snapshot file by name; only names this module creates are accepted."""
    if not SNAPSHOT_NAME.match(name or ""):
        raise BackupError("Unknown snapshot.")
    path = backups_dir() / name
    if not path.exists():
        raise BackupError("Unknown snapshot.")
    return path


def restore_snapshot(name: str) -> dict:
    path = snapshot_path(name)
    kind = name.split("-", 1)[0]
    content = json.loads(path.read_text(encoding="utf-8"))
    if kind == "inventory":
        _check_inventory(content)
    elif not isinstance(content, dict) or (kind == "lists" and not isinstance(content.get("lists"), list)):
        raise BackupError("The snapshot is damaged.")
    with json_lock:
        _snapshot_before_restore(kind)
        write_json_atomic(_paths()[kind], content)
    return summarize(content) if kind == "inventory" else {}


def main(argv=None) -> int:
    """Command line, e.g. for automated backups on the server:

        python backup.py export > vibehammer-$(date +%F).json
        python backup.py export -o backup.json
        python backup.py restore backup.json
        python backup.py list

    In a container: docker exec vibehammer python backup.py export > file.json
    """
    import argparse
    import sys

    parser = argparse.ArgumentParser(prog="backup.py", description="Back up or restore Vibehammer data.")
    sub = parser.add_subparsers(dest="command", required=True)
    export = sub.add_parser("export", help="write a backup (to stdout unless -o is given)")
    export.add_argument("-o", "--output", help="file to write instead of stdout")
    restore = sub.add_parser("restore", help="replace the data with a backup file (current state is snapshotted)")
    restore.add_argument("file", help="backup file, or - for stdin")
    sub.add_parser("list", help="list the automatic snapshots")
    args = parser.parse_args(argv)

    if args.command == "export":
        text = json.dumps(export_backup(), indent=2, ensure_ascii=False) + "\n"
        if args.output:
            Path(args.output).write_text(text, encoding="utf-8")
            print(f"Backup written to {args.output}", file=sys.stderr)
        else:
            sys.stdout.write(text)
        return 0

    if args.command == "restore":
        try:
            raw = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
            summary = restore_backup(json.loads(raw))
        except (OSError, ValueError) as e:  # BackupError is a ValueError, as is bad JSON
            print(f"Restore failed: {e}", file=sys.stderr)
            return 1
        print("Restored: {models} models in {armies} armies, {own_armies} own armies, "
              "{notebooks} notebooks. The previous state is kept as a snapshot.".format(**summary), file=sys.stderr)
        return 0

    for snap in list_snapshots():
        note = " (before a restore)" if snap["before_restore"] else ""
        print(f"{snap['modified']}  {snap['name']}{note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
