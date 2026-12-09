import http.server
import socket
import sys
import threading
from pathlib import Path

import pytest

import desktop


def test_default_data_dir_macos(monkeypatch):
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    assert desktop.default_data_dir("darwin") == (
        Path.home() / "Library" / "Application Support" / "vibehammer50k"
    )


def test_default_data_dir_linux_xdg(monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", "/tmp/xdg-test")
    assert desktop.default_data_dir("linux") == Path("/tmp/xdg-test") / "vibehammer50k"


def test_default_data_dir_linux_default(monkeypatch):
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    assert desktop.default_data_dir("linux") == Path.home() / ".local" / "share" / "vibehammer50k"


def test_default_data_dir_windows(monkeypatch):
    monkeypatch.setenv("APPDATA", r"C:\Users\x\AppData\Roaming")
    assert desktop.default_data_dir("win32") == Path(r"C:\Users\x\AppData\Roaming") / "vibehammer50k"


def test_resolve_data_dir_env(monkeypatch, tmp_path):
    monkeypatch.setenv("VIBEHAMMER_DATA", str(tmp_path))
    assert desktop.resolve_data_dir() == tmp_path


def test_resolve_data_dir_default(monkeypatch):
    monkeypatch.delenv("VIBEHAMMER_DATA", raising=False)
    assert desktop.resolve_data_dir() == desktop.default_data_dir()


def test_headless_mode_flag():
    assert desktop.headless_mode(["--headless"], {}) is True
    assert desktop.headless_mode([], {}) is False


def test_headless_mode_env():
    assert desktop.headless_mode([], {"VIBEHAMMER_HEADLESS": "1"}) is True
    assert desktop.headless_mode([], {"VIBEHAMMER_HEADLESS": "true"}) is True
    assert desktop.headless_mode([], {"VIBEHAMMER_HEADLESS": "yes"}) is True
    assert desktop.headless_mode([], {"VIBEHAMMER_HEADLESS": "0"}) is False
    assert desktop.headless_mode([], {}) is False


def test_free_port():
    port = desktop.free_port()
    assert isinstance(port, int)
    assert 1024 < port < 65536


def test_wait_for_app_timeout():
    assert desktop.wait_for_app("http://127.0.0.1:1", timeout=0.5) is False


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


def test_wait_for_app_success():
    server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert desktop.wait_for_app(f"http://127.0.0.1:{port}", timeout=5) is True
    finally:
        server.shutdown()
        server.server_close()


def test_main_without_pywebview(monkeypatch, tmp_path, capsys):
    """Without pywebview, the launcher says so and exits before touching anything."""
    monkeypatch.setenv("VIBEHAMMER_DATA", str(tmp_path))
    # Simulate pywebview being absent even on machines where it is installed.
    monkeypatch.setitem(sys.modules, "webview", None)
    assert desktop.main() == 1
    assert "pywebview" in capsys.readouterr().err
    # The launcher exits before creating anything in the data directory.
    assert not (tmp_path / "wh40k.db").exists()
