"""Subida de archivos adjuntos."""
import asyncio

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from app.api.deps import Services, ServicesDep
from app.schemas import Attachment
from app.services.documents import MAX_BYTES

router = APIRouter(prefix="/api/attachments", tags=["adjuntos"])


async def save_upload(name: str, request: Request, services: Services) -> Attachment:
    """Lee y guarda un archivo, que va tal cual en el cuerpo de la petición."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BYTES:
            raise HTTPException(413, f"«{name}» es demasiado grande. El máximo son {MAX_BYTES // 1000**2} MB.")
    return await asyncio.to_thread(services.documents.save, name, bytes(data))


@router.post("", status_code=201)
async def upload(name: str, request: Request, services: ServicesDep) -> Attachment:
    return await save_upload(name, request, services)


@router.get("/{attachment_id}")
async def preview(attachment_id: str, services: ServicesDep) -> FileResponse:
    path = services.documents.preview(attachment_id)
    if path is None:
        raise HTTPException(404, "Ese adjunto no tiene imagen.")
    return FileResponse(path)


@router.delete("/{attachment_id}", status_code=204)
async def delete(attachment_id: str, services: ServicesDep) -> None:
    if services.orchestrator.store.attachment_used(attachment_id):
        raise HTTPException(409, "Ese archivo forma parte de una conversación o un proyecto.")
    services.documents.delete(attachment_id)