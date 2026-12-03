"""Browser tests: the real app in a headless Chromium (make e2e).

Each session starts the app on a free port with its own data folder (empty
collection, no saved lists), so the player's data is never touched. Every test
fails on a JavaScript error or a failed request in the page; screenshots go to
e2e-results/ (git-ignored) for a look at the layout.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "e2e-results"
IPAD = {"width": 1024, "height": 768}
PHONE = {"width": 390, "height": 844}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory):
    """The app's data folder for this session (collection, lists, notebooks)."""
    return tmp_path_factory.mktemp("data")


@pytest.fixture(scope="session")
def server(data_dir):
    data = data_dir
    db = ROOT / "wh40k.db"
    if not db.exists():
        pytest.skip("wh40k.db missing: run make db")
    (data / "wh40k.db").symlink_to(db)            # read-only use of the rules data
    port = _free_port()
    env = {**os.environ, "VIBEHAMMER_DATA": str(data), "OLLAMA_URL": "http://127.0.0.1:9"}   # no AI here
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/api/config", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.2)
    else:
        proc.kill()
        pytest.fail("app did not start: " + proc.stderr.read().decode()[-2000:])
    yield url
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture(scope="session")
def api(server):
    """Calls the API as the app's frontend does (with its header)."""
    client = httpx.Client(base_url=server, headers={"X-Vibehammer": "1"}, timeout=60)
    yield client
    client.close()


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def page(browser, server, request):
    """A fresh page at iPad size; fails the test on JS errors or failed requests."""
    context = browser.new_context(viewport=IPAD, has_touch=True)
    pg = context.new_page()
    problems: list[str] = []
    pg.on("pageerror", lambda e: problems.append(f"JS error: {e}"))
    pg.on("console", lambda m: problems.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
    pg.on("response", lambda r: problems.append(f"HTTP {r.status} {r.request.method} {r.url}")
          if r.status >= 400 and "/api/llm/" not in r.url else None)   # no AI server in tests
    pg.goto(server)
    pg.wait_for_load_state("networkidle")
    yield pg
    SHOTS.mkdir(exist_ok=True)
    pg.screenshot(path=SHOTS / f"{request.node.name}.png", full_page=True)
    context.close()
    assert not problems, "\n".join(problems)


def shot(page, name: str, size: dict | None = None):
    """An extra screenshot, optionally at another screen size."""
    SHOTS.mkdir(exist_ok=True)
    if size:
        page.set_viewport_size(size)
        page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / f"{name}.png", full_page=True)


def seed_list(api, roster: dict, name: str = "E2E list") -> str:
    """A saved Necron list, checked by the server like an edited one."""
    result = api.post("/api/validate", json={"faction_id": "necrons", "roster": roster}).json()
    saved = api.post("/api/lists", json={"faction_id": "necrons", "opponent_faction": "orks",
                                         "points_limit": 2000, "name": name, "result": result})
    assert saved.status_code == 200, saved.text
    return saved.json()["id"]
