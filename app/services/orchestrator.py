"""Une conversación y modelo: guarda, enruta al proveedor y emite eventos."""
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing

from app.providers.base import ProviderError, Status
from app.providers.registry import Registry
from app.schemas import Attachment, Message
from app.services.documents import DocumentStore
from app.services.store import ConversationStore

log = logging.getLogger(__name__)
Event = tuple[str, dict]


class Orchestrator:
    def __init__(self, registry: Registry, store: ConversationStore,
                 documents: DocumentStore | None = None) -> None:
        self.registry = registry
        self.store = store
        self.documents = documents

    def _with_files(self, messages: list[Message], vision: bool) -> list[Message]:
        """Añade a cada mensaje el contenido de sus adjuntos."""
        ready = []
        for message in messages:
            if message.attachments:
                text, images = self.documents.contents(message.attachments)
                if images and not vision:
                    images = []
                    text += "\n\n[Aquí había imágenes que no puedes ver.]"
                message = message.model_copy(update={
                    "content": f"{text}\n\n{message.content}".strip(), "images": images})
            ready.append(message)
        return ready

    def _merge_same_role(self, messages: list[Message]) -> list[Message]:
        """Junta turnos seguidos del mismo autor: algunos modelos exigen que se alternen."""
        merged: list[Message] = []
        for message in messages:
            if merged and merged[-1].role == message.role:
                previous = merged[-1]
                merged[-1] = previous.model_copy(update={
                    "content": f"{previous.content}\n\n{message.content}".strip(),
                    "images": [*previous.images, *message.images],
                    "attachments": [*previous.attachments, *message.attachments],
                })
            else:
                merged.append(message)
        return merged

    async def reply(self, conversation_id: str, content: str, model_id: str,
                    attachments: list[Attachment] | None = None) -> AsyncIterator[Event]:
        """Eventos: start, status y delta (varios) y, al final, done o error."""
        provider, model, info = self.registry.resolve(model_id)
        self.store.add_message(conversation_id, Message(
            role="user", content=content, attachments=attachments or []))
        conversation = self.store.get(conversation_id)

        project = self.store.get_project(conversation.project_id) if conversation.project_id else None
        instructions = project.instructions if project else ""
        messages = conversation.messages
        if project and project.files:
            # Van con el primer mensaje: así el modelo los lee una vez y los tiene siempre.
            first = messages[0]
            messages = [first.model_copy(update={"attachments": [*project.files, *first.attachments]}),
                        *messages[1:]]
        history = self._merge_same_role(self._with_files(messages, info.vision))
        chunks: list[str] = []
        finished = False
        try:
            yield "start", {"title": conversation.title}
            # aclosing corta también la petición al modelo si pulsas Detener.
            async with aclosing(provider.stream(model, history, instructions)) as stream:
                async for item in stream:
                    if isinstance(item, Status):
                        yield "status", {"text": item.text}
                    elif item:
                        chunks.append(item)
                        yield "delta", {"text": item}
            if not chunks:
                raise ProviderError("El modelo no ha devuelto texto. Prueba a reformular el mensaje.")
            finished = True
        except ProviderError as exc:
            yield "error", {"message": str(exc)}
        except Exception:
            log.exception("Fallo inesperado en %s", model_id)
            yield "error", {"message": "El modelo no ha podido responder. Revisa el registro del servidor."}
        finally:
            # También se ejecuta si el navegador corta la conexión (botón Detener).
            if chunks:
                self.store.add_message(conversation_id, Message(
                    role="assistant", content="".join(chunks), model_id=model_id,
                    model_name=info.name, stopped=not finished,
                ))
        if finished:
            yield "done", {}