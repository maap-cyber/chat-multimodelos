import json
from collections.abc import AsyncIterator
from contextlib import aclosing

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.api.deps import ConversationDep, OrchestratorDep
from app.schemas import Conversation, ConversationProject, ConversationSummary, SendMessage

router = APIRouter(prefix="/api/conversations", tags=["conversaciones"])


@router.get("")
async def list_conversations(orchestrator: OrchestratorDep) -> list[ConversationSummary]:
    return orchestrator.store.list()


def _check_project(project_id: str | None, orchestrator: OrchestratorDep) -> None:
    if project_id is not None and orchestrator.store.get_project(project_id) is None:
        raise HTTPException(404, "Ese proyecto ya no existe.")

@router.post("", status_code=201)
async def create_conversation(
    orchestrator: OrchestratorDep, body: ConversationProject | None = None
) -> Conversation:
    project_id = body.project_id if body else None
    _check_project(project_id, orchestrator)
    return orchestrator.store.create(project_id)


@router.get("/{conversation_id}")
async def read_conversation(conversation: ConversationDep) -> Conversation:
    return conversation

@router.patch("/{conversation_id}", status_code=204)
async def move_conversation(
    body: ConversationProject, conversation: ConversationDep, orchestrator: OrchestratorDep
) -> None:
    _check_project(body.project_id, orchestrator)
    orchestrator.store.move(conversation.id, body.project_id)


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(conversation: ConversationDep, orchestrator: OrchestratorDep) -> None:
    orchestrator.store.delete(conversation.id)
    for message in conversation.messages:
        for attachment in message.attachments:
            orchestrator.documents.delete(attachment.id)


@router.post("/{conversation_id}/messages")
async def send_message(
    body: SendMessage, conversation: ConversationDep, orchestrator: OrchestratorDep
) -> StreamingResponse:
    """Responde en streaming con Server-Sent Events."""
    try:
        _, _, model = orchestrator.registry.resolve(body.model_id)
    except KeyError:
        raise HTTPException(400, "Ese modelo no está disponible.") from None
    project = orchestrator.store.get_project(conversation.project_id) if conversation.project_id else None
    if project and project.local_only and not model.local:
        raise HTTPException(400, f"El proyecto «{project.name}» solo admite modelos locales. Elige otro modelo.")
    attachments = [orchestrator.documents.get(i) for i in body.attachments]
    if None in attachments:
        raise HTTPException(400, "Un archivo adjunto ya no existe. Vuelve a adjuntarlo.")
    visible = [*attachments, *(project.files if project else [])]
    if not model.vision and any(a.kind == "image" for a in visible):
        raise HTTPException(400, f"{model.name} no entiende imágenes. Elige otro modelo.")

    async def events() -> AsyncIterator[str]:
        reply = orchestrator.reply(conversation.id, body.content, body.model_id, attachments or [])
        async with aclosing(reply):
            async for name, data in reply:
                yield f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        events(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
