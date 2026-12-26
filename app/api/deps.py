"""Acceso a los servicios compartidos que crea `main.create_app`."""
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.config import Settings
from app.local.downloads import ModelLibrary
from app.local.engine import Engine
from app.providers.cloud import CloudProvider
from app.schemas import Conversation
from app.services.orchestrator import Orchestrator
from app.services.documents import DocumentStore


@dataclass
class Services:
    settings: Settings
    orchestrator: Orchestrator
    cloud: dict[str, CloudProvider]
    library: ModelLibrary
    engine: Engine
    documents: DocumentStore


def get_services(request: Request) -> Services:
    return request.app.state.services


ServicesDep = Annotated[Services, Depends(get_services)]


def get_orchestrator(services: ServicesDep) -> Orchestrator:
    return services.orchestrator


OrchestratorDep = Annotated[Orchestrator, Depends(get_orchestrator)]


def get_conversation(conversation_id: str, orchestrator: OrchestratorDep) -> Conversation:
    conversation = orchestrator.store.get(conversation_id)
    if conversation is None:
        raise HTTPException(404, "Esa conversación ya no existe.")
    return conversation


ConversationDep = Annotated[Conversation, Depends(get_conversation)]
