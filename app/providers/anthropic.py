"""Claude, a través de la API de Anthropic."""
from collections.abc import AsyncIterator

import anthropic

from app.providers.base import ProviderError
from app.providers.cloud import CloudProvider, explain
from app.schemas import Message

MAX_TOKENS = 32_000  # tope por respuesta; cada modelo puede tener uno menor

UNFINISHED = {
    "max_tokens": "La respuesta ha llegado al límite de longitud.",
    "model_context_window_exceeded": "La conversación ya no cabe en este modelo. Empieza una nueva.",
    "refusal": "Claude ha rechazado responder a este mensaje.",
}


def _message(message: Message) -> dict:
    if not message.images:
        return {"role": message.role, "content": message.content}
    images = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}
              for data in message.images]
    return {"role": message.role, "content": [*images, {"type": "text", "text": message.content}]}


class AnthropicProvider(CloudProvider):
    key = "anthropic"
    name = "Claude"
    company = "Anthropic"
    color = "#b4541a"
    key_url = "https://platform.claude.com/settings/keys"

    def _client(self, api_key: str) -> anthropic.AsyncAnthropic:
        return anthropic.AsyncAnthropic(api_key=api_key, base_url=self.base_url)

    async def fetch_models(self, api_key: str) -> list[dict]:
        try:
            async with self._client(api_key) as client:
                models = [m async for m in client.models.list(limit=100)]
        except anthropic.AnthropicError as exc:
            raise explain(exc, anthropic, self.company) from exc
        models.sort(key=lambda m: m.created_at, reverse=True)
        return [{"id": m.id, "name": m.display_name, "max_tokens": m.max_tokens or MAX_TOKENS}
                for m in models]

    async def stream(self, model: str, messages: list[Message],
                     instructions: str = "") -> AsyncIterator[str]:
        limit = next((m["max_tokens"] for m in self.catalog() if m["id"] == model), MAX_TOKENS)
        try:
            async with self._client(self.require_key()) as client, client.messages.stream(
                model=model,
                max_tokens=min(limit, MAX_TOKENS),
                messages=[_message(m) for m in messages],
                **({"system": instructions} if instructions else {}),
            ) as stream:
                async for text in stream.text_stream:
                    yield text
                final = await stream.get_final_message()
        except anthropic.AnthropicError as exc:
            raise explain(exc, anthropic, self.company) from exc
        if final.stop_reason in UNFINISHED:
            raise ProviderError(UNFINISHED[final.stop_reason])