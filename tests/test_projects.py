import io
import json

from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from app.services.settings_store import SettingsStore
from tests.conftest import text_of
from tests.fake_web import GOOD_KEY, web


def upload(client, name, data):
    response = client.post("/api/attachments", params={"name": name}, content=data)
    assert response.status_code == 201, response.text
    return response.json()


def png():
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(out, "PNG")
    return out.getvalue()


def test_text_attachment_reaches_the_model(client, conversation, send):
    note = upload(client, "nota.txt", "El código secreto es 42.".encode())
    assert note["kind"] == "text" and note["tokens"] > 0
    response = client.post(f"/api/conversations/{conversation}/messages", json={
        "content": "¿Qué dice el archivo?", "model_id": "demo:eco", "attachments": [note["id"]],
    })
    assert response.status_code == 200, response.text
    events = []
    for block in response.text.strip().split("\n\n"):
        name, data = block.split("\n", 1)
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    answer = text_of(events)
    assert "El código secreto es 42." in answer
    saved = client.get(f"/api/conversations/{conversation}").json()["messages"][0]
    assert saved["attachments"][0]["id"] == note["id"]
    assert client.delete(f"/api/attachments/{note['id']}").status_code == 409


def test_image_requires_a_vision_model(client, conversation):
    image = upload(client, "foto.png", png())
    assert image["kind"] == "image" and image["tokens"] >= 1000
    response = client.post(f"/api/conversations/{conversation}/messages", json={
        "content": "Mira esto", "model_id": "demo:eco", "attachments": [image["id"]],
    })
    assert response.status_code == 400 and "no entiende imágenes" in response.json()["detail"]


def test_missing_attachment_is_rejected(client, conversation):
    response = client.post(f"/api/conversations/{conversation}/messages", json={
        "content": "Hola", "model_id": "demo:eco", "attachments": ["0" * 32],
    })
    assert response.status_code == 400 and "adjunto" in response.json()["detail"]


def test_unused_attachment_can_be_deleted(client):
    note = upload(client, "suelto.txt", b"temporal")
    assert client.delete(f"/api/attachments/{note['id']}").status_code == 204


def test_project_instructions_reach_openai(client):
    project = client.post("/api/projects", json={"name": "Informe"}).json()
    client.patch(f"/api/projects/{project['id']}", json={"instructions": "Responde en verso."})
    conversation = client.post("/api/conversations", json={"project_id": project["id"]}).json()["id"]
    client.put("/api/cloud/openai", json={"api_key": GOOD_KEY})
    response = client.post(f"/api/conversations/{conversation}/messages", json={
        "content": "Hola", "model_id": "openai:gpt-6-sol",
    })
    assert response.status_code == 200, response.text
    assert web.state.requests[-1]["instructions"] == "Responde en verso."


def test_local_only_project_rejects_cloud_models(client):
    project = client.post("/api/projects", json={"name": "Privado"}).json()
    client.patch(f"/api/projects/{project['id']}", json={"local_only": True})
    conversation = client.post("/api/conversations", json={"project_id": project["id"]}).json()["id"]
    client.put("/api/cloud/anthropic", json={"api_key": GOOD_KEY})
    blocked = client.post(f"/api/conversations/{conversation}/messages", json={
        "content": "Hola", "model_id": "anthropic:claude-6",
    })
    assert blocked.status_code == 400 and "solo admite modelos locales" in blocked.json()["detail"]
    allowed = client.post(f"/api/conversations/{conversation}/messages", json={
        "content": "Hola", "model_id": "demo:eco",
    })
    assert allowed.status_code == 200


def test_project_images_require_vision(client):
    project = client.post("/api/projects", json={"name": "Fotos"}).json()
    image = client.post(f"/api/projects/{project['id']}/files", params={"name": "plano.png"}, content=png())
    assert image.status_code == 201, image.text
    conversation = client.post("/api/conversations", json={"project_id": project["id"]}).json()["id"]
    response = client.post(f"/api/conversations/{conversation}/messages", json={
        "content": "Describe el plano", "model_id": "demo:eco",
    })
    assert response.status_code == 400 and "no entiende imágenes" in response.json()["detail"]


def test_project_files_are_read_on_reply(client):
    project = client.post("/api/projects", json={"name": "Notas"}).json()
    added = client.post(f"/api/projects/{project['id']}/files", params={"name": "dato.txt"},
                        content="La sala es la 12.".encode())
    assert added.status_code == 201, added.text
    conversation = client.post("/api/conversations", json={"project_id": project["id"]}).json()["id"]
    response = client.post(f"/api/conversations/{conversation}/messages", json={
        "content": "¿Qué sala?", "model_id": "demo:eco",
    })
    assert response.status_code == 200, response.text
    events = []
    for block in response.text.strip().split("\n\n"):
        name, data = block.split("\n", 1)
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    assert "La sala es la 12." in text_of(events)


def test_corrupt_settings_do_not_block_startup(settings):
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "ajustes.json").write_text("{no vale", "utf-8")
    store = SettingsStore(settings.data_dir / "ajustes.json")
    assert store.section("openai") == {}
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        assert client.get("/api/cloud").status_code == 200


def test_orphan_attachments_are_removed_on_startup(settings, client):
    note = upload(client, "olvidado.txt", b"sin enviar")
    folder = settings.data_dir / "adjuntos" / note["id"]
    assert folder.exists()
    with TestClient(create_app(settings), base_url="http://localhost"):
        assert not folder.exists()
