"""Contrato que cumple todo proveedor de modelos."""
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass

from app.schemas import Message, ModelInfo


class ProviderError(Exception):
    """Fallo con un mensaje apto para mostrar al usuario."""


@dataclass
class Status:
    """Aviso de lo que está pasando antes de que haya texto ("Cargando el modelo…")."""
    text: str


def chat_message(message: Message) -> dict:
    """Mensaje en el formato «chat completions», que usan Gemini y llama.cpp."""
    if not message.images:
        return {"role": message.role, "content": message.content}
    images = [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{data}"}}
              for data in message.images]
    return {"role": message.role, "content": [*images, {"type": "text", "text": message.content}]}


def chat_messages(messages: list[Message], instructions: str) -> list[dict]:
    """Conversación completa en ese mismo formato, con las instrucciones delante."""
    system = [{"role": "system", "content": instructions}] if instructions else []
    return [*system, *(chat_message(m) for m in messages)]


class Provider(ABC):
    key: str  # prefijo de sus modelos: "openai" -> "openai:gpt-…"

    @abstractmethod
    def models(self) -> list[ModelInfo]:
        """Modelos que aparecen en el selector."""

    @abstractmethod
    def stream(self, model: str, messages: list[Message],
               instructions: str = "") -> AsyncIterator[str | Status]:
        """Genera la respuesta en fragmentos de texto, con avisos opcionales.

        `model` llega sin prefijo. `messages` es el historial completo y puede
        incluir respuestas de otros modelos. `instructions` son las del proyecto. Se implementa con `async def` +
        `yield`; los fallos se lanzan como ProviderError.
        """