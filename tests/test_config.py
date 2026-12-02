"""Server configuration: defaults from the environment, key protection, data dir."""
import json

import app as app_module
import llm
import meta


def test_config_endpoint(client):
    cfg = client.get("/api/config").json()
    assert set(cfg) == {"ollama_url", "ollama_model", "openai_url", "claude_model", "llm_urls_locked"}
    assert cfg["llm_urls_locked"] is False


def test_openai_key_only_goes_to_the_configured_server(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    assert llm._openai_headers(llm.DEFAULT_OPENAI_URL) == {"Authorization": "Bearer sk-secret"}
    assert llm._openai_headers(llm.DEFAULT_OPENAI_URL + "/") == {"Authorization": "Bearer sk-secret"}
    # Anyone who can open the app could otherwise point it at their own server.
    assert llm._openai_headers("http://attacker.example/v1") == {}


def test_locked_urls_ignore_the_browser(monkeypatch):
    assert app_module.llm_url("ollama", "http://elsewhere:11434") == "http://elsewhere:11434"
    assert app_module.llm_url("ollama", "") == app_module.DEFAULT_OLLAMA_URL
    monkeypatch.setattr(app_module, "LOCK_LLM_URLS", True)
    assert app_module.llm_url("ollama", "http://169.254.169.254/") == app_module.DEFAULT_OLLAMA_URL
    assert app_module.llm_url("openai", "http://attacker.example/v1") == app_module.DEFAULT_OPENAI_URL


def test_meta_falls_back_to_the_shipped_briefing_until_saved(tmp_path, monkeypatch):
    data_meta = tmp_path / "data" / "meta_guides.json"
    data_meta.parent.mkdir()
    monkeypatch.setattr(meta, "META_PATH", data_meta)
    assert meta.get_faction_meta("necrons")["preferred_detachments"]       # shipped default
    meta.save_faction_meta("necrons", {"preferred_detachments": ["Awakened Dynasty (3 DP)"],
                                       "core_combos": [], "avoid_units": []})
    assert json.loads(data_meta.read_text())["necrons"]["preferred_detachments"] == ["Awakened Dynasty (3 DP)"]
    assert meta.get_faction_meta("necrons")["preferred_detachments"] == ["Awakened Dynasty (3 DP)"]
