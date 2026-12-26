"""Modelos GPT, a través de la Responses API de OpenAI."""
import re
from collections.abc import AsyncIterator

import openai

from app.providers.base import ProviderError
from app.providers.cloud import CloudProvider, explain
from app.schemas import Message

# La API lista todo (imagen, voz, embeddings…) sin decir qué modelos son de chat,
# así que se filtran por nombre.
CHAT = re.compile(r"^(gpt-\d|o\d|chat-latest)")
NOT_CHAT = re.compile(
    r"image|live|audio|realtime|transcribe|tts|search|instruct|deep-research"
    r"|healthcare|cyber|rosalind|codex|-\d{4}-\d{2}-\d{2}$|-\d{4}$|preview")


def pretty_name(model_id: str) -> str:
    """gpt-6.3-astra -> GPT-6.3 Astra"""
    parts = model_id.split("-")
    if parts[0] == "gpt" and len(parts) > 1:
        return " ".join([f"GPT-{parts[1]}", *(p.capitalize() for p in parts[2:])])
    if model_id == "chat-latest":
        return "ChatGPT (el más reciente)"
    return model_id

def _message(message: Message) -> dict:
    if not message.images:
        return {"role": message.role, "content": message.content}
    images = [{"type": "input_image", "detail": "auto", "image_url": f"data:image/jpeg;base64,{data}"}
              for data in message.images]
    return {"role": message.role, "content": [*images, {"type": "input_text", "text": message.content}]}

class OpenAIProvider(CloudProvider):
    key = "openai"
    name = "GPT"
    company = "OpenAI"
    color = "#2f5bea"
    key_url = "https://platform.openai.com/api-keys"

    def _client(self, api_key: str) -> openai.AsyncOpenAI:
        return openai.AsyncOpenAI(api_key=api_key, base_url=self.base_url)

    async def fetch_models(self, api_key: str) -> list[dict]:
        try:
            async with self._client(api_key) as client:
                models = [m async for m in client.models.list()]
        except openai.OpenAIError as exc:
            raise explain(exc, openai, self.company) from exc
        chat = [m for m in models if CHAT.match(m.id) and not NOT_CHAT.search(m.id)]
        chat.sort(key=lambda m: m.created, reverse=True)
        return [{"id": m.id, "name": pretty_name(m.id)} for m in chat]

    async def stream(self, model: str, messages: list[Message],
                     instructions: str = "") -> AsyncIterator[str]:
        try:
            async with self._client(self.require_key()) as client:
                events = await client.responses.create(
                    model=model,
                    input=[_message(m) for m in messages],
                    **({"instructions": instructions} if instructions else {}),
                    store=False,  # OpenAI no guarda la conversación en tu cuenta
                    stream=True,
                )
                async for event in events:
                    if event.type in ("response.output_text.delta", "response.refusal.delta"):
                        yield event.delta
                    elif event.type == "response.incomplete":
                        raise ProviderError("La respuesta se ha quedado a medias por un límite de OpenAI.")
                    elif event.type == "response.failed":
                        error = event.response.error
                        raise ProviderError(f"OpenAI ha fallado. {error.message if error else ''}".strip())
                    elif event.type == "error":
                        raise ProviderError(f"OpenAI ha fallado. {event.message}")
        except openai.OpenAIError as exc:
            raise explain(exc, openai, self.company) from exc
