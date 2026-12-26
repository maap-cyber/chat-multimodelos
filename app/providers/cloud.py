"""Parte común de los proveedores que funcionan con clave de API."""
import logging
from abc import abstractmethod

from app.providers.base import Provider, ProviderError
from app.schemas import ModelInfo
from app.services.settings_store import SettingsStore

log = logging.getLogger(__name__)
VISIBLE_BY_DEFAULT = 4


class CloudProvider(Provider):
    name: str
    company: str
    color: str
    key_url: str  # dónde se crea la clave

    def __init__(self, store: SettingsStore, base_url: str, env_key: str = "") -> None:
        self.store = store
        self.base_url = base_url
        self.env_key = env_key.strip()

    @abstractmethod
    async def fetch_models(self, api_key: str) -> list[dict]:
        """Modelos de chat de la cuenta, del más nuevo al más antiguo.

        Cada uno es un dict con "id" y "name" (y lo que necesite `stream`).
        Sirve también para validar la clave.
        """

    @property
    def api_key(self) -> str:
        return self.env_key or self.store.section(self.key).get("api_key", "")

    def require_key(self) -> str:
        if not self.api_key:
            raise ProviderError(f"Falta la clave de {self.company}. Añádela en «Modelos».")
        return self.api_key

    async def connect(self, api_key: str) -> None:
        models = await self.fetch_models(api_key)  # lanza ProviderError si no vale
        self.store.update(self.key, api_key=api_key, models=models)

    def disconnect(self) -> None:
        self.store.remove(self.key)

    async def refresh(self) -> None:
        self.store.update(self.key, models=await self.fetch_models(self.require_key()))

    async def refresh_quietly(self) -> None:
        """Al arrancar: si no hay red, se sigue con la última lista conocida."""
        try:
            await self.refresh()
        except ProviderError as exc:
            log.warning("No se ha actualizado la lista de %s: %s", self.name, exc)

    def catalog(self) -> list[dict]:
        return self.store.section(self.key).get("models", []) if self.api_key else []

    def visible_ids(self) -> list[str]:
        chosen = self.store.section(self.key).get("visible")
        ids = [m["id"] for m in self.catalog()]
        return ids[:VISIBLE_BY_DEFAULT] if chosen is None else [i for i in ids if i in chosen]

    def set_visible(self, ids: list[str]) -> None:
        self.store.update(self.key, visible=ids)

    def models(self) -> list[ModelInfo]:
        visible = set(self.visible_ids())
        return [ModelInfo(id=f"{self.key}:{m['id']}", name=m["name"], provider=self.company,
                          description="En la nube, con tu clave", color=self.color, vision=True)
                for m in self.catalog() if m["id"] in visible]

    def status(self) -> dict:
        visible = set(self.visible_ids())
        return {
            "key": self.key, "name": self.name, "company": self.company, "color": self.color,
            "key_url": self.key_url, "connected": bool(self.api_key),
            "from_env": bool(self.env_key),
            "hint": self.api_key[-4:] if len(self.api_key) > 12 else "",
            "models": [{"id": m["id"], "name": m["name"], "visible": m["id"] in visible}
                       for m in self.catalog()],
        }


def explain(exc: Exception, sdk, company: str) -> ProviderError:
    """Traduce los errores de los SDK de Anthropic y OpenAI, que comparten nombres."""
    if isinstance(exc, ProviderError):
        return exc
    detail = _detail(exc)
    if isinstance(exc, sdk.AuthenticationError):
        text = f"{company} no reconoce la clave. Comprueba que la has copiado entera."
    elif isinstance(exc, sdk.PermissionDeniedError):
        text = f"Tu clave de {company} no tiene permiso para esto. {detail}"
    elif getattr(exc, "code", None) == "insufficient_quota" or "credit balance" in str(exc).lower():
        text = f"Tu cuenta de {company} no tiene saldo. Añádelo en su web para seguir."
    elif isinstance(exc, sdk.RateLimitError):
        text = f"Has llegado al límite de uso de {company}. Espera un momento y reintenta."
    elif isinstance(exc, sdk.NotFoundError):
        text = "Tu cuenta no tiene acceso a este modelo. Elige otro."
    elif isinstance(exc, sdk.APITimeoutError):
        text = f"{company} ha tardado demasiado en responder. Reinténtalo."
    elif isinstance(exc, sdk.APIConnectionError):
        text = f"No se puede conectar con {company}. Comprueba tu conexión."
    elif isinstance(exc, sdk.InternalServerError):
        text = f"{company} está saturado o tiene una incidencia. Reinténtalo en unos minutos."
    else:
        text = f"{company} ha rechazado la petición. {detail}"
    return ProviderError(text.strip())


def _detail(exc: Exception) -> str:
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        inner = body.get("error", body)
        if isinstance(inner, dict) and inner.get("message"):
            return str(inner["message"])
    return str(getattr(exc, "message", "") or exc)
