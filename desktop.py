"""Desktop launcher: starts the web app locally and shows it in a native window.

Run with `make desktop` or `python desktop.py`. With PyInstaller (see
desktop.spec) this becomes a portable desktop app for Linux and macOS (and
probably Windows).

The rules database is built on first start (into the data directory), so a
fresh install works out of the box.

`--headless` (or VIBEHAMMER_HEADLESS=1) serves the web app without opening a
window: no pywebview needed, nothing blocks, Ctrl+C stops the app. Use it in
CI and on servers; opening a window in CI hangs the build.
"""
import os
import socket
import sys
import threading
import time
from pathlib import Path

APP_TITLE = "Vibehammer 50.000"
APP_DIR_NAME = "vibehammer50k"


def default_data_dir(platform: str | None = None) -> Path:
    """Where the player's data lives when VIBEHAMMER_DATA is not set."""
    p = platform or sys.platform
    if p == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    if p.startswith("win"):
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return base / APP_DIR_NAME
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / APP_DIR_NAME


def resolve_data_dir() -> Path:
    env = os.environ.get("VIBEHAMMER_DATA")
    return Path(env) if env else default_data_dir()


def headless_mode(argv=None, environ=None) -> bool:
    """Headless mode serves the app without opening a window (CI, servers)."""
    argv = argv if argv is not None else sys.argv[1:]
    environ = environ if environ is not None else os.environ
    return "--headless" in argv or environ.get("VIBEHAMMER_HEADLESS", "").lower() in ("1", "true", "yes")


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for_app(url: str, timeout: float = 60.0) -> bool:
    import httpx

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{url}/api/config", timeout=1.0).status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(0.2)
    return False


def ensure_database() -> None:
    from config import DB_PATH

    if DB_PATH.exists():
        return
    print("Building the rules database (first start only, takes a minute)...")
    import build_db

    build_db.build_sqlite_from_40kdc()


def main() -> int:
    headless = headless_mode()
    if not headless:
        try:
            import webview
        except ImportError:
            print(
                "pywebview is not installed. Install the desktop dependencies first:\n"
                "  pip install -r requirements-desktop.txt   (or just: make desktop)",
                file=sys.stderr,
            )
            return 1

    data_dir = resolve_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    # Must be set before anything imports config (it reads it at import time).
    os.environ["VIBEHAMMER_DATA"] = str(data_dir)

    ensure_database()

    import uvicorn

    from app import app

    port = free_port()
    url = f"http://127.0.0.1:{port}"

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))

    if headless:
        # No window: serve on the main thread until Ctrl+C.
        print(f"{APP_TITLE} running at {url} (headless)")
        server.run()
        return 0

    # The web app runs in a daemon thread so the main thread stays free for the
    # GUI loop (pywebview needs it); uvicorn skips signal-handler installation
    # outside the main thread.
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    if not wait_for_app(url):
        print("The app did not come up in time.", file=sys.stderr)
        server.should_exit = True
        return 1

    print(f"{APP_TITLE} running at {url}")
    webview.create_window(APP_TITLE, url, width=1280, height=800, resizable=True)
    webview.start()

    server.should_exit = True
    thread.join(timeout=5)
    return 0


if __name__ == "__main__":
    sys.exit(main())
