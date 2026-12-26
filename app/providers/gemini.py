"""Gemini, a través de la API de Google."""
import re
from collections.abc import AsyncIterator

import httpx
import openai

from app.providers.base import ProviderError, chat_messages
from app.providers.cloud import CloudProvider, explain
from app.schemas import Message

# Variantes que no sirven para chatear por texto o que duplican a otra.
NOT_CHAT = re.compile(
    r"image|live|audio|tts|transcribe|translate|embedding|robotics|computer"
    r"|banana|omni|customtools|latest|exp|-\d{3}$")
# Con nivel gratuito a diciembre de 2026: salen primero y ya marcados.
FIRST = ["gemini-helium", "gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite"]


class GeminiProvider(CloudProvider):
    key = "gemini"
    name = "Gemini"
    company = "Google"
    color = "#b0357f"
    key_url = "https://aistudio.google.com/apikey"

    async def fetch_models(self, api_key: str) -> list[dict]:
        try:
            async with httpx.AsyncClient(timeout=30) as http:
                response = await http.get(
                    f"{self.base_url}/models", params={"pageSize": 1000},
                    headers={"x-goog-api-key": api_key})
        except (httpx.HTTPError, UnicodeEncodeError) as exc:
            raise ProviderError("No se puede conectar con Google. Comprueba tu conexión y la clave.") from exc
        if response.status_code in (400, 401, 403):
            raise ProviderError("Google no reconoce la clave. Comprueba que la has copiado entera.")
        if response.status_code != 200:
            raise ProviderError(f"Google ha respondido con un error {response.status_code}. Reinténtalo.")

        models = []
        for m in response.json().get("models", []):
            model_id = m["name"].removeprefix("models/")
            if (model_id.startswith("gemini-") and not NOT_CHAT.search(model_id)
                    and "generateContent" in m.get("supportedGenerationMethods", [])):
                models.append({"id": model_id, "name": m.get("displayName") or model_id})
        models.sort(key=lambda m: FIRST.index(m["id"]) if m["id"] in FIRST else len(FIRST))
        return models

    async def stream(self, model: str, messages: list[Message],
                     instructions: str = "") -> AsyncIterator[str]:
        finish = None
        try:
            # Google acepta el mismo formato que OpenAI, así que sirve su librería.
            async with openai.AsyncOpenAI(
                    api_key=self.require_key(), base_url=f"{self.base_url}/openai/") as client:
                chunks = await client.chat.completions.create(
                    model=model, stream=True,
                    messages=chat_messages(messages, instructions))
                async for chunk in chunks:
                    if chunk.choices:
                        finish = chunk.choices[0].finish_reason or finish
                        yield chunk.choices[0].delta.content or ""
        except openai.OpenAIError as exc:
            raise explain(exc, openai, self.company) from exc
        if finish == "length":
            raise ProviderError("La respuesta ha llegado al límite de longitud.")
        if finish == "content_filter":
            raise ProviderError("Google ha bloqueado la respuesta por sus filtros de contenido.")