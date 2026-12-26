"""Proyectos: agrupan conversaciones y les dan instrucciones y archivos comunes."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.attachments import save_upload
from app.api.deps import OrchestratorDep, ServicesDep
from app.schemas import Attachment, Project, ProjectChanges, ProjectName

MAX_FILES = 20

router = APIRouter(prefix="/api/projects", tags=["proyectos"])


def get_project(project_id: str, orchestrator: OrchestratorDep) -> Project:
    project = orchestrator.store.get_project(project_id)
    if project is None:
        raise HTTPException(404, "Ese proyecto ya no existe.")
    return project


ProjectDep = Annotated[Project, Depends(get_project)]


@router.get("")
async def list_projects(orchestrator: OrchestratorDep) -> list[Project]:
    return orchestrator.store.list_projects()


@router.post("", status_code=201)
async def create_project(body: ProjectName, orchestrator: OrchestratorDep) -> Project:
    return orchestrator.store.create_project(body.name)


@router.patch("/{project_id}")
async def update_project(project: ProjectDep, body: ProjectChanges, orchestrator: OrchestratorDep) -> Project:
    orchestrator.store.update_project(project.id, body)
    return orchestrator.store.get_project(project.id)


@router.delete("/{project_id}", status_code=204)
async def delete_project(project: ProjectDep, orchestrator: OrchestratorDep) -> None:
    """Sus conversaciones no se borran: pasan a no tener proyecto. Sus archivos sí."""
    orchestrator.store.delete_project(project.id)
    for file in project.files:
        orchestrator.documents.delete(file.id)


@router.post("/{project_id}/files", status_code=201)
async def add_file(name: str, project: ProjectDep, request: Request, services: ServicesDep) -> Attachment:
    if len(project.files) >= MAX_FILES:
        raise HTTPException(400, f"Un proyecto admite hasta {MAX_FILES} archivos.")
    file = await save_upload(name, request, services)
    store = services.orchestrator.store
    if store.get_project(project.id) is None:  # borrado mientras se leía el archivo
        services.documents.delete(file.id)
        raise HTTPException(404, "Ese proyecto ya no existe.")
    store.add_project_file(project.id, file)
    return file


@router.delete("/{project_id}/files/{file_id}", status_code=204)
async def delete_file(file_id: str, project: ProjectDep, orchestrator: OrchestratorDep) -> None:
    if orchestrator.store.delete_project_file(project.id, file_id):
        orchestrator.documents.delete(file_id)