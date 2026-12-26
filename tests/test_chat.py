import asyncio

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.providers.demo import DemoProvider
from app.providers.registry import Registry
from app.services.orchestrator import Orchestrator
from app.services.store import ConversationStore
from tests.conftest import text_of


@pytest.fixture
def messages(client, conversation):
    return lambda: client.get(f"/api/conversations/{conversation}").json()["messages"]


def test_page_and_default_model(client):
    assert client.get("/").status_code == 200
    assert client.get("/api/models").json()["default"] == "demo:eco"


def test_streams_and_saves(send, messages):
    events = send("Hola\nmundo", "demo:eco")
    assert events[0][0] == "start" and events[-1][0] == "done"
    assert text_of(events) == "Has escrito:\n\nHola\nmundo"
    assert [m["role"] for m in messages()] == ["user", "assistant"]


def test_switching_model_keeps_context(send, messages):
    send("Primera pregunta", "demo:eco")
    answer = text_of(send("Segunda", "demo:contexto"))
    assert "**3** mensajes" in answer and "Primera pregunta" in answer
    assert [m["model_name"] for m in messages()] == [None, "Eco", None, "Contexto"]


def test_provider_error_keeps_partial_answer(send, messages):
    assert send("Hola", "demo:fallo")[-1][0] == "error"
    assert messages()[-1]["stopped"] and messages()[-1]["content"]


def test_stopping_keeps_partial_answer():
    store = ConversationStore(":memory:")
    conversation = store.create()
    orchestrator = Orchestrator(Registry([DemoProvider(delay=0)]), store)

    async def read_two_events():
        stream = orchestrator.reply(conversation.id, "uno dos tres", "demo:eco")
        await anext(stream)
        await anext(stream)
        await stream.aclose()

    asyncio.run(read_two_events())
    last = store.get(conversation.id).messages[-1]
    assert last.stopped and last.content == "Has "


def test_conversations_survive_restart(settings, client, send):
    send("Recuérdame", "demo:eco")
    with TestClient(create_app(settings), base_url="http://localhost") as other:
        saved = other.get("/api/conversations").json()
        assert saved[0]["title"] == "Recuérdame"
        assert len(other.get(f"/api/conversations/{saved[0]['id']}").json()["messages"]) == 2


def test_rejects_bad_requests(client, conversation):
    url = f"/api/conversations/{conversation}/messages"
    assert client.post(url, json={"content": "x", "model_id": "nope:x"}).status_code == 400
    assert client.post(url, json={"content": "  ", "model_id": "demo:eco"}).status_code == 422
    assert client.get("/api/conversations/nope").status_code == 404


def test_failed_reply_without_text_keeps_history_usable(send, messages):
    assert send("Primera", "demo:vacio")[-1][0] == "error"
    assert [m["role"] for m in messages()] == ["user"]
    answer = text_of(send("Segunda", "demo:eco"))
    assert "Primera" in answer and "Segunda" in answer


def test_delete(client, conversation, send):
    send("Hola", "demo:eco")
    assert client.delete(f"/api/conversations/{conversation}").status_code == 204
    assert client.get("/api/conversations").json() == []


def test_other_websites_cannot_use_it(client):
    assert client.post("/api/conversations", headers={"Origin": "https://malo.example"}).status_code == 403
    assert client.get("/api/cloud", headers={"Host": "malo.example"}).status_code == 403
    assert client.post("/api/conversations", headers={"Origin": "http://localhost"}).status_code == 201
