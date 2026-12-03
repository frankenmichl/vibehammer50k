import json
import shutil

import httpx
import pytest

import config
import database
import inventory
import meta
import saved_lists
from build_db import build_sqlite_from_40kdc


@pytest.fixture(scope="session", autouse=True)
def test_db(tmp_path_factory):
    """Build a fresh wh40k.db once per test run, never touching the real one."""
    db_path = tmp_path_factory.mktemp("db") / "wh40k.db"
    build_sqlite_from_40kdc(db_path)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(database, "DB_PATH", db_path)
        yield db_path


@pytest.fixture(autouse=True)
def data_files(tmp_path, monkeypatch):
    """Per-test inventory.json (empty) and a copy of the real meta_guides.json."""
    inv_path = tmp_path / "inventory.json"
    meta_path = tmp_path / "meta_guides.json"
    shutil.copy(config.META_PATH, meta_path)
    monkeypatch.setattr(inventory, "INVENTORY_PATH", inv_path)
    monkeypatch.setattr(meta, "META_PATH", meta_path)
    monkeypatch.setattr(saved_lists, "LISTS_PATH", tmp_path / "lists.json")
    return {"inventory": inv_path, "meta": meta_path, "lists": tmp_path / "lists.json"}


@pytest.fixture
def write_inventory(data_files):
    def _write(faction_id: str, units: list[dict]):
        data_files["inventory"].write_text(
            json.dumps({"factions": {faction_id: {"units": units}}}), encoding="utf-8"
        )
    return _write


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app import app
    return TestClient(app, headers={"X-Vibehammer": "1"})   # as the app's own frontend sends


@pytest.fixture
def fake_ollama(monkeypatch):
    """Replace Ollama with a queue of canned chat replies.

    Usage: requests = fake_ollama(["reply 1", {"json": "reply 2"}, ...]).
    Dicts are sent as JSON strings, exceptions are raised as transport errors;
    once the queue is empty, "{}" is returned. Replies are streamed as NDJSON.
    The returned list collects every request body sent to /api/chat.
    """
    real_client = httpx.AsyncClient

    def install(replies, status_code=200):
        queue = list(replies)
        requests = []

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": [{"name": "fake:1b"}]})
            if request.url.path.endswith("/models"):
                return httpx.Response(200, json={"data": [{"id": "gpt-fake"}, {"id": "another"}]})
            requests.append(json.loads(request.content))
            reply = queue.pop(0) if queue else "{}"
            if isinstance(reply, Exception):
                raise reply
            if not isinstance(reply, str):
                reply = json.dumps(reply)
            if status_code >= 400:
                return httpx.Response(status_code, json={"error": reply})
            if request.url.path.endswith("/chat/completions"):
                # OpenAI-compatible servers stream SSE "data:" lines.
                half = len(reply) // 2
                events = [{"choices": [{"delta": {"content": part}}]} for part in (reply[:half], reply[half:])]
                body = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
                return httpx.Response(status_code, content=body)
            # Ollama streams NDJSON: a thinking chunk, the answer in two pieces, then done.
            half = len(reply) // 2
            chunks = [
                {"message": {"role": "assistant", "content": "", "thinking": "hmm"}},
                {"message": {"role": "assistant", "content": reply[:half]}},
                {"message": {"role": "assistant", "content": reply[half:]}},
                {"message": {"role": "assistant", "content": ""}, "done": True},
            ]
            return httpx.Response(status_code, content="\n".join(json.dumps(c) for c in chunks))

        def factory(*args, **kwargs):
            return real_client(*args, transport=httpx.MockTransport(handler), **kwargs)

        monkeypatch.setattr(httpx, "AsyncClient", factory)
        return requests

    return install
