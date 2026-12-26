"""Modelos descargados de Hugging Face que se ejecutan en este equipo."""
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import openai

from app.local.downloads import ModelLibrary
from app.local.engine import Engine
from app.providers.base import Provider, ProviderError, Status, chat_messages
from app.schemas import Message, ModelInfo


def _entries(payload: dict) -> list[dict]:
    items = [*(payload.get("data") or []), *(payload.get("models") or [])]
    return [item for item in items if isinstance(item, dict)]


def _model_arg(item: dict) -> str | None:
    args = (item.get("status") or {}).get("args") or []
    if "--model" in args:
        index = args.index("--model")
        if index + 1 < len(args):
            return args[index + 1]
    return item.get("path") or item.get("model")


def _same_file(path: Path, label: str) -> bool:
    """True si la etiqueta del motor corresponde a este .gguf, sea cual sea el modelo."""
    if label in {path.name, path.stem, str(path), path.as_posix()}:
        return True
    if Path(label).name in {path.name, path.stem}:
        return True
    if "/" not in label and "\\" not in label:
        return Path(label).stem == path.stem
    try:
        return Path(label).resolve() == path.resolve()
    except OSError:
        return False


def _listed_name(path: Path, payload: dict) -> str | None:
    """Identificador con el que el motor anuncia este archivo, si lo reconoce."""
    for item in _entries(payload):
        labels = [item.get("id"), _model_arg(item), *(item.get("aliases") or [])]
        labels = [label for label in labels if label]
        if any(_same_file(path, label) for label in labels):
            return item.get("id") or labels[0]
    return None


async def engine_model(url: str, api_key: str, path: Path) -> str:
    """Nombre que hay que enviar en la petición. El servicio de llama.cpp registra cada
    archivo sin la extensión .gguf; llama-server clásico usa la ruta completa."""
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        async with httpx.AsyncClient(timeout=5, trust_env=False) as http:
            for endpoint in ("/v1/models", "/models"):
                response = await http.get(f"{url}{endpoint}", headers=headers)
                if response.status_code == 404:
                    continue
                response.raise_for_status()
                name = _listed_name(path, response.json())
                if name:
                    return name
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        pass
    # El servicio exige el nombre sin extensión; el servidor clásico ignora este campo.
    return path.stem


class LocalProvider(Provider):
    key = "local"
    color = "#0b7f62"

    def __init__(self, library: ModelLibrary, engine: Engine) -> None:
        self.library = library
        self.engine = engine

    def models(self) -> list[ModelInfo]:
        return [ModelInfo(id=f"local:{m['repo']}", name=m["name"], provider="En tu equipo",
                          description="Gratis y sin conexión", color=self.color, vision=m["vision"], local=True)
                for m in self.library.items() if m["state"] == "ready"]

    async def stream(self, model: str, messages: list[Message],
                     instructions: str = "") -> AsyncIterator[str | Status]:
        path = self.library.path_of(model)
        if path is None:
            raise ProviderError("Ese modelo ya no está descargado.")
        if self.engine.busy.locked():
            yield Status("Esperando a que termine otra respuesta local…")
        async with self.engine.busy:
            if not self.engine.is_loaded(path):
                yield Status("Cargando el modelo en memoria…")
            url, api_key = await self.engine.load(path)
            yield Status("Pensando…")
            # llama.cpp ofrece la misma API que OpenAI.
            http = openai.DefaultAsyncHttpxClient(trust_env=False)
            finish = None
            try:
                async with openai.AsyncOpenAI(base_url=f"{url}/v1", api_key=api_key, http_client=http,
                                              timeout=1800, max_retries=0) as client:
                    chunks = await client.chat.completions.create(
                        model=await engine_model(url, api_key, path), stream=True,
                        messages=chat_messages(messages, instructions))
                    async for chunk in chunks:
                        if chunk.choices:
                            finish = chunk.choices[0].finish_reason or finish
                            yield chunk.choices[0].delta.content or ""
            except openai.BadRequestError as exc:
                if "context" in str(exc).lower():
                    raise ProviderError("La conversación ya no cabe en este modelo. Empieza una nueva "
                                        "o cambia a uno de la nube.") from exc
                raise ProviderError(f"El modelo local ha rechazado la petición. {exc}") from exc
            except (openai.OpenAIError, httpx.HTTPError) as exc:
                raise ProviderError("El modelo local se ha cerrado inesperadamente. Puede faltar "
                                    "memoria; prueba uno más pequeño.") from exc
        if finish == "length":
            raise ProviderError("La respuesta ha llenado el contexto del modelo.")
