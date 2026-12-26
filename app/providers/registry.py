"""Catálogo de proveedores activos."""
from app.providers.base import Provider
from app.schemas import ModelInfo


class Registry:
    def __init__(self, providers: list[Provider]) -> None:
        self._providers = {p.key: p for p in providers}

    def models(self) -> list[ModelInfo]:
        return [m for p in self._providers.values() for m in p.models()]

    def resolve(self, model_id: str) -> tuple[Provider, str, ModelInfo]:
        """"demo:eco" -> (DemoProvider, "eco", datos). KeyError si no existe."""
        info = next((m for m in self.models() if m.id == model_id), None)
        if info is None:
            raise KeyError(model_id)
        key, _, model = model_id.partition(":")
        return self._providers[key], model, info
