import time
from pathlib import Path

import psutil
import pytest

from app.local.catalog import CATALOG, fit
from app.local.downloads import choose_file, choose_vision
from app.providers.local import _listed_name
from tests.conftest import text_of
from tests.fake_web import MODEL, VISION, web

REPO = CATALOG[0]["repo"]


def find(client, repo=REPO):
    return next((m for m in client.get("/api/local").json()["models"] if m["repo"] == repo), None)


def wait(client, *states, repo=REPO):
    for _ in range(200):
        model = find(client, repo)
        if model["state"] in states:
            return model
        time.sleep(0.02)
    raise AssertionError(model)


def test_download_and_chat(client, send, settings):
    client.post("/api/local/download", json={"repo": REPO})
    wait(client, "ready")
    folder = settings.data_dir / "modelos" / REPO
    assert (folder / "m-Q4_K_M.gguf").read_bytes() == MODEL
    assert (folder / "mmproj.gguf").read_bytes() == VISION
    events = send("hola", f"local:{REPO}")
    assert [d["text"] for n, d in events if n == "status"] == ["Cargando el modelo en memoria…", "Pensando…"]
    assert text_of(events).strip() == "Local dice: hola"
    # La segunda vez ya está cargado.
    assert [d["text"] for n, d in send("más", f"local:{REPO}") if n == "status"] == ["Pensando…"]
    client.post("/api/local/delete", json={"repo": REPO})
    assert find(client)["state"] == "available"
    assert not (settings.data_dir / "modelos" / REPO).exists()


def test_pause_and_resume(client):
    web.state.slow = 0.05
    client.post("/api/local/download", json={"repo": REPO})
    for _ in range(100):
        if find(client)["done"]:
            break
        time.sleep(0.02)
    client.post("/api/local/pause", json={"repo": REPO})
    done = wait(client, "paused")["done"]
    assert 0 < done < len(MODEL)
    web.state.slow = 0
    client.post("/api/local/download", json={"repo": REPO})
    wait(client, "ready")
    assert web.state.requests == [0, done]


def test_corrupt_download_is_discarded(client):
    web.state.corrupt = True
    client.post("/api/local/download", json={"repo": REPO})
    model = wait(client, "error")
    assert "dañado" in model["error"] and model["done"] == 0


def test_incompatible_repo_is_explained(client):
    response = client.post("/api/local/download", json={"repo": "autor/Vacio-GGUF"})
    assert response.status_code == 400 and "compatible" in response.json()["detail"]
    assert find(client, "autor/Vacio-GGUF") is None


def test_search_hides_unusable(client):
    found = client.get("/api/local/search", params={"q": "mini"}).json()
    assert [m["repo"] for m in found] == ["autor/Mini-GGUF"]
    assert found[0]["license"] == "mit"


@pytest.mark.parametrize("repo", ["../x", "a/..", "a/b/c", "/etc/passwd", "a"])
def test_rejects_dangerous_names(client, repo):
    for action in ("download", "delete"):
        assert client.post(f"/api/local/{action}", json={"repo": repo}).status_code == 400


def test_model_that_cannot_load(client, send, settings):
    client.post("/api/local/download", json={"repo": REPO})
    wait(client, "ready")
    path = settings.data_dir / "modelos" / REPO / "m-Q4_K_M.gguf"
    path.write_bytes(b"MAL!" + MODEL[4:])
    assert "no ha podido cargarse" in send("hola", f"local:{REPO}")[-1][1]["message"]


def test_engine_stops_with_the_app(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app
    app = create_app(settings)
    with TestClient(app, base_url="http://localhost") as client:
        client.post("/api/local/download", json={"repo": REPO})
        wait(client, "ready")
        c = client.post("/api/conversations").json()["id"]
        client.post(f"/api/conversations/{c}/messages", json={"content": "x", "model_id": f"local:{REPO}"})
        pid = app.state.services.engine._process.pid
    with pytest.raises(psutil.NoSuchProcess):
        psutil.Process(pid)


def test_fit():
    assert [fit(gb, 16) for gb in (5.7, 12.1, 20)] == ["bien", "justo", "no cabe"]


def test_choose_file_accepts_nested_gguf():
    entry = choose_file([
        {"type": "file", "path": "sub/m-Q4_K_M.gguf"},
        {"type": "file", "path": "mmproj-f16.gguf"},
    ])
    assert entry["path"] == "sub/m-Q4_K_M.gguf"


def test_choose_vision_falls_back_to_any_mmproj():
    entry = choose_vision([{"type": "file", "path": "mmproj-Q4_K_M.gguf"}])
    assert entry["path"] == "mmproj-Q4_K_M.gguf"


@pytest.mark.parametrize("filename", [
    "LFM3-1.7B-Q4_K_M.gguf",
    "Qwen3.5-4B-Q4_K_M.gguf",
    "gemma-4-E4B-it-Q4_K_M.gguf",
    "gpt-oss-20b-MXFP4.gguf",
    "sub/Qwen3.5-9B-Q4_K_M.gguf",
])
def test_listed_name_follows_each_model_file(filename):
    path = Path("data/modelos/autor/modelo") / filename
    listed = {"data": [{
        "id": path.stem, "aliases": [],
        "status": {"args": ["llama", "serve-child", "--alias", path.stem, "--model", str(path)]},
    }]}
    assert _listed_name(path, listed) == path.stem
    assert _listed_name(path, {"data": [{"id": str(path), "aliases": [str(path)]}]}) == str(path)


def test_listed_name_ignores_another_loaded_model():
    path = Path("data/modelos/unsloth/Qwen3.5-4B-GGUF/Qwen3.5-4B-Q4_K_M.gguf")
    other = {"data": [{"id": "LFM3-1.7B-Q4_K_M", "aliases": [],
                       "status": {"args": ["--model", "data/modelos/LiquidAI/LFM3.gguf"]}}]}
    assert _listed_name(path, other) is None
