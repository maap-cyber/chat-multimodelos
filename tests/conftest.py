import json
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.fake_web import web


@pytest.fixture(scope="session")
def web_url():
    server = uvicorn.Server(uvicorn.Config(web, port=0, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.01)
    return f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"


@pytest.fixture
def settings(tmp_path, web_url):
    web.state.requests, web.state.corrupt, web.state.slow = [], False, 0.0
    return Settings(
        _env_file=None, data_dir=tmp_path, demo_models=True, default_model="demo:eco",
        anthropic_api_key="", openai_api_key="", gemini_api_key="",
        hf_endpoint=f"{web_url}/hf", anthropic_base_url=f"{web_url}/anthropic",
        openai_base_url=f"{web_url}/openai/v1", gemini_base_url=f"{web_url}/gemini",
        llama_bin=str(Path(__file__).with_name("fake_engine.py")))


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        yield client


@pytest.fixture
def conversation(client):
    return client.post("/api/conversations").json()["id"]


@pytest.fixture
def send(client, conversation):
    def _send(content, model_id):
        response = client.post(f"/api/conversations/{conversation}/messages",
                               json={"content": content, "model_id": model_id})
        assert response.status_code == 200, response.text
        events = []
        for block in response.text.strip().split("\n\n"):
            name, data = block.split("\n", 1)
            events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
        return events
    return _send


def text_of(events):
    return "".join(data["text"] for name, data in events if name == "delta")
