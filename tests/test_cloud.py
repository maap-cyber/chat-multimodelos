import os
import stat

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import text_of
from tests.fake_web import GOOD_KEY, web


def names(client, provider):
    return [m["name"] for m in client.get("/api/models").json()["models"] if m["id"].startswith(provider)]


def test_bad_key_is_explained_and_not_saved(client):
    for provider in ("anthropic", "openai", "gemini"):
        response = client.put(f"/api/cloud/{provider}", json={"api_key": "mala"})
        assert response.status_code == 400 and "no reconoce la clave" in response.json()["detail"]
    assert not any(p["connected"] for p in client.get("/api/cloud").json())


def test_key_is_private(client, settings):
    client.put("/api/cloud/anthropic", json={"api_key": f" {GOOD_KEY}\n"})
    text = client.get("/api/cloud").text
    assert GOOD_KEY not in text and '"hint":"1234"' in text
    if os.name == "posix":
        assert stat.S_IMODE((settings.data_dir / "ajustes.json").stat().st_mode) == 0o600


def test_claude(client, send):
    client.put("/api/cloud/anthropic", json={"api_key": GOOD_KEY})
    assert names(client, "anthropic") == ["Claude 6", "Claude 5", "Claude 4", "Claude 3"]
    events = send("Hola", "anthropic:claude-6")
    assert text_of(events) == "Hola desde Claude" and events[-1][0] == "done"
    assert web.state.requests[-1]["max_tokens"] == 6000
    events = send("prohibido", "anthropic:claude-6")
    assert events[-1][0] == "error" and "rechazado" in events[-1][1]["message"]


def test_openai_lists_only_chat_models(client, send):
    client.put("/api/cloud/openai", json={"api_key": GOOD_KEY})
    assert names(client, "openai") == ["ChatGPT (el más reciente)", "GPT-6.3 Astra", "GPT-6 Sol"]
    assert text_of(send("Hola", "openai:gpt-6-sol")) == "Hola desde GPT"
    assert web.state.requests[-1]["store"] is False
    assert "no tiene saldo" in send("sin saldo", "openai:gpt-6-sol")[-1][1]["message"]


def test_gemini_lists_chat_models_and_answers(client, send):
    client.put("/api/cloud/gemini", json={"api_key": GOOD_KEY})
    assert names(client, "gemini") == ["Gemini 3.8 Flash", "Gemini 2.5 Pro"]
    events = send("Hola", "gemini:gemini-3.8-flash")
    assert text_of(events) == "Hola desde Gemini" and events[-1][0] == "done"


def test_claude_after_empty_failure(client, send):
    client.put("/api/cloud/anthropic", json={"api_key": GOOD_KEY})
    send("Primera", "demo:vacio")
    events = send("Segunda", "anthropic:claude-6")
    assert events[-1][0] == "done" and text_of(events) == "Hola desde Claude"


def test_context_crosses_providers(client, send):
    for provider in ("openai", "anthropic"):
        client.put(f"/api/cloud/{provider}", json={"api_key": GOOD_KEY})
    send("Uno", "openai:gpt-6-sol")
    send("Dos", "anthropic:claude-6")
    assert [m["content"] for m in web.state.requests[-1]["messages"]] == ["Uno", "Hola desde GPT", "Dos"]


def test_choose_visible_models_and_disconnect(client):
    client.put("/api/cloud/anthropic", json={"api_key": GOOD_KEY})
    client.put("/api/cloud/anthropic/visible", json={"ids": ["claude-1"]})
    assert names(client, "anthropic") == ["Claude 1"]
    client.delete("/api/cloud/anthropic")
    assert names(client, "anthropic") == []


@pytest.mark.parametrize("url", ["http://127.0.0.1:9", None])
def test_key_from_env_and_offline_start(settings, url):
    settings.anthropic_api_key = GOOD_KEY
    settings.anthropic_base_url = url or settings.anthropic_base_url
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        assert client.get("/api/cloud").json()[0]["from_env"]
