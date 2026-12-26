"""Punto de entrada: uvicorn app.main:app --reload"""
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import attachments, conversations, models, projects
from app.services.documents import DocumentStore
from app.api.deps import Services
from app.config import STATIC_DIR, Settings
from app.local.downloads import ModelLibrary
from app.local.engine import Engine
from app.providers.anthropic import AnthropicProvider
from app.providers.base import ProviderError
from app.providers.demo import DemoProvider
from app.providers.local import LocalProvider
from app.providers.openai import OpenAIProvider
from app.providers.registry import Registry
from app.security import LocalOnly
from app.services.orchestrator import Orchestrator
from app.services.settings_store import SettingsStore
from app.services.store import ConversationStore
from app.providers.gemini import GeminiProvider


def build_services(settings: Settings) -> Services:
    """Crea y conecta todas las piezas. Los proveedores nuevos se añaden aquí."""
    data = settings.data_dir
    data.mkdir(parents=True, exist_ok=True)
    saved = SettingsStore(data / "ajustes.json")
    cloud = [
        AnthropicProvider(saved, settings.anthropic_base_url, settings.anthropic_api_key),
        OpenAIProvider(saved, settings.openai_base_url, settings.openai_api_key),
        GeminiProvider(saved, settings.gemini_base_url, settings.gemini_api_key),
    ]
    library = ModelLibrary(data / "modelos", settings.hf_endpoint)
    engine = Engine(data, settings.local_context, settings.llama_bin)
    providers = [*cloud, LocalProvider(library, engine)]
    if settings.demo_models:
        providers.append(DemoProvider())
    store = ConversationStore(data / "conversaciones.db")
    documents = DocumentStore(data / "adjuntos")
    return Services(settings, Orchestrator(Registry(providers), store, documents),
                    {p.key: p for p in cloud}, library, engine, documents)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        services = app.state.services = build_services(settings)
        services.documents.discard_unused(services.orchestrator.store.used_attachment_ids())
        refreshing = [asyncio.create_task(p.refresh_quietly())
                      for p in services.cloud.values() if p.api_key]
        yield
        for task in refreshing:
            task.cancel()
        await services.library.close()
        services.engine.stop()
        services.orchestrator.store.close()

    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.add_middleware(LocalOnly)
    app.include_router(models.router)
    app.include_router(projects.router)
    app.include_router(attachments.router)
    app.include_router(conversations.router)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.exception_handler(ProviderError)
    async def provider_error(_: Request, exc: ProviderError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, 400)

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()
