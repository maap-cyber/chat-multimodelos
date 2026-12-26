"""Selector de modelos y pantalla «Modelos»: claves de la nube y descargas locales."""
import shutil

import psutil
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import ServicesDep
from app.local.catalog import CATALOG, CATEGORIES, fit
from app.local.downloads import GB
from app.providers.cloud import CloudProvider

router = APIRouter(prefix="/api", tags=["modelos"])


class ApiKey(BaseModel):
    api_key: str = Field(min_length=1, max_length=500)


class Visible(BaseModel):
    ids: list[str]


class Repo(BaseModel):
    repo: str = Field(max_length=200)


@router.get("/models")
async def list_models(services: ServicesDep) -> dict:
    models = services.orchestrator.registry.models()
    ids = [m.id for m in models]
    wanted = services.settings.default_model
    return {"models": models, "default": wanted if wanted in ids else next(iter(ids), None),
            "local_context": services.settings.local_context}


# ---------- Nube ----------

@router.get("/cloud")
async def cloud_status(services: ServicesDep) -> list[dict]:
    return [p.status() for p in services.cloud.values()]


def _cloud(services: ServicesDep, key: str) -> CloudProvider:
    if key not in services.cloud:
        raise HTTPException(404, "Ese proveedor no existe.")
    return services.cloud[key]


@router.put("/cloud/{key}")
async def connect(key: str, body: ApiKey, services: ServicesDep) -> dict:
    provider = _cloud(services, key)
    await provider.connect(body.api_key.strip())
    return provider.status()


@router.delete("/cloud/{key}")
async def disconnect(key: str, services: ServicesDep) -> dict:
    provider = _cloud(services, key)
    provider.disconnect()
    return provider.status()


@router.post("/cloud/{key}/refresh")
async def refresh(key: str, services: ServicesDep) -> dict:
    provider = _cloud(services, key)
    await provider.refresh()
    return provider.status()


@router.put("/cloud/{key}/visible")
async def set_visible(key: str, body: Visible, services: ServicesDep) -> dict:
    provider = _cloud(services, key)
    provider.set_visible(body.ids)
    return provider.status()


# ---------- Local ----------

def _ram_gb() -> float:
    return psutil.virtual_memory().total / GB


@router.get("/local")
async def local_status(services: ServicesDep) -> dict:
    ram = _ram_gb()
    library = services.library
    items = {i["repo"]: {**i, "gb": round(i["size"] / GB, 1)} for i in library.items()}
    catalog = [{**m, "state": "available", **items.pop(m["repo"], {})} for m in CATALOG]
    # Los que has encontrado con el buscador van después de los recomendados.
    models = [{**m, "fit": fit(m["gb"], ram)} for m in [*catalog, *items.values()]]
    good = [m["repo"] for m in models[:len(CATALOG)] if m["fit"] == "bien"]
    return {
        "engine": services.engine.status(), "models": models,
        "recommended": good[-1] if good else None,
        "categories": [{"note": "", **c, "key": key} for key, c in CATEGORIES.items()],
        "ram_gb": round(ram), "free_gb": round(shutil.disk_usage(library.folder).free / GB),
    }


@router.get("/local/search")
async def search(services: ServicesDep, q: str = "", category: str = "chat") -> list[dict]:
    if category not in CATEGORIES:
        raise HTTPException(400, "Esa categoría no existe.")
    ram = _ram_gb()
    found = await services.library.search(q.strip()[:100], category)
    return [{**m, "fit": fit(m["gb"], ram) if m["runs"] else None} for m in found]


@router.post("/local/engine", status_code=202)
async def install_engine(services: ServicesDep) -> None:
    services.engine.install()


@router.post("/local/download", status_code=202)
async def download(body: Repo, services: ServicesDep) -> None:
    await services.library.start(body.repo)
    services.engine.install()  # no hace nada si ya está


@router.post("/local/pause", status_code=204)
async def pause(body: Repo, services: ServicesDep) -> None:
    await services.library.pause(body.repo)


@router.post("/local/delete", status_code=204)
async def delete(body: Repo, services: ServicesDep) -> None:
    path = services.library.path_of(body.repo)
    if path and services.engine.is_loaded(path):
        if services.engine.busy.locked():
            raise HTTPException(409, "Ese modelo está respondiendo. Espera a que termine.")
        services.engine.stop()
    await services.library.delete(body.repo)
