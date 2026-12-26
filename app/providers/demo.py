"""Modelos simulados para probar el circuito completo sin claves de API."""
import asyncio
import re
from collections.abc import AsyncIterator

from app.providers.base import Provider, ProviderError
from app.schemas import Message, ModelInfo


class DemoProvider(Provider):
    key = "demo"

    def __init__(self, delay: float = 0.03) -> None:
        self.delay = delay

    def models(self) -> list[ModelInfo]:
        return [
            ModelInfo(id="demo:eco", name="Eco", provider="Demo", color="#6b4fc4", local=True,
                      description="Repite tu mensaje"),
            ModelInfo(id="demo:contexto", name="Contexto", provider="Demo", color="#6b4fc4", local=True,
                      description="Resume el historial que recibe"),
            ModelInfo(id="demo:fallo", name="Fallo", provider="Demo", color="#6b4fc4", local=True,
                      description="Falla a mitad, para probar errores"),
            ModelInfo(id="demo:vacio", name="Vacío", provider="Demo", color="#6b4fc4", local=True,
                      description="Falla sin devolver texto"),
        ]

    async def stream(self, model: str, messages: list[Message],
                     instructions: str = "") -> AsyncIterator[str]:
        if model == "vacio":
            raise ProviderError("El modelo de prueba ha fallado a propósito.")
        text = {
            "eco": self._echo,
            "contexto": self._context,
            "fallo": lambda _: "Empiezo a responder y entonces ",
        }[model](messages)
        for chunk in re.findall(r"\S+\s*|\s+", text):
            await asyncio.sleep(self.delay)
            yield chunk
        if model == "fallo":
            raise ProviderError("El modelo de prueba ha fallado a propósito.")

    @staticmethod
    def _echo(messages: list[Message]) -> str:
        return f"Has escrito:\n\n{messages[-1].content}"

    @staticmethod
    def _context(messages: list[Message]) -> str:
        lines = [f"He recibido **{len(messages)}** mensajes de esta conversación:", ""]
        for m in messages:
            who = "Tú" if m.role == "user" else m.model_id
            summary = " ".join(m.content.split())
            if len(summary) > 60:
                summary = summary[:60].rstrip() + "…"
            lines.append(f"- **{who}**: {summary}")
        return "\n".join(lines)