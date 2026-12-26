"""Datos que comparten la API, el orquestador y los proveedores."""
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

def _new_id() -> str:
    return uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ModelInfo(BaseModel):
    id: str  # "proveedor:modelo", p. ej. "anthropic:claude-opus-5-6"
    name: str
    provider: str  # nombre visible del proveedor
    description: str = ""
    color: str = "#2f5bea"  # identifica al modelo en la interfaz
    vision: bool = False  # entiende imágenes
    local: bool = False  # se ejecuta en este equipo

class Attachment(BaseModel):
    id: str = Field(default_factory=_new_id)
    name: str
    kind: Literal["image", "text"]
    note: str = ""
    tokens: int = 0  # cuánto ocupa, aproximadamente, en la memoria del modelo

class Message(BaseModel):
    id: str = Field(default_factory=_new_id)
    role: Literal["user", "assistant"]
    content: str
    attachments: list[Attachment] = Field(default_factory=list)
    images: list[str] = Field(default_factory=list, exclude=True)  # base64; no se guarda
    model_id: str | None = None  # quién respondió (solo en "assistant")
    model_name: str | None = None  # para mostrarlo aunque el modelo ya no exista
    stopped: bool = False  # la respuesta se cortó antes de terminar
    created_at: datetime = Field(default_factory=_now)


class Conversation(BaseModel):
    id: str = Field(default_factory=_new_id)
    title: str = "Nueva conversación"
    project_id: str | None = None
    messages: list[Message] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class ConversationSummary(BaseModel):
    id: str
    title: str
    project_id: str | None = None
    updated_at: datetime


class ConversationProject(BaseModel):
    project_id: str | None = None  # None = sin proyecto


class Project(BaseModel):
    id: str = Field(default_factory=_new_id)
    name: str
    instructions: str = ""  # se envían al modelo en cada mensaje del proyecto
    local_only: bool = False  # no admite modelos de la nube
    files: list[Attachment] = Field(default_factory=list)  # los reciben todas sus conversaciones
    created_at: datetime = Field(default_factory=_now)


class ProjectName(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=80)

class ProjectChanges(BaseModel):
    """Solo se cambia lo que se envía."""
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=80)
    instructions: str | None = Field(default=None, max_length=8000)
    local_only: bool | None = None

class SendMessage(BaseModel):
    content: str = Field(max_length=100_000)
    model_id: str
    attachments: list[str] = Field(default_factory=list, max_length=5)  # ids de adjuntos ya subidos
    images: list[str] = Field(default_factory=list, exclude=True)  # base64; no se guarda

    @field_validator("content")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("El mensaje está vacío")
        return value
