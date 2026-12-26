"""Configuración, leída de variables de entorno o del archivo .env."""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

import sys

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

# Carpeta donde van data/, .env y motor/: la del .exe si está compilada; si no, la del proyecto.
APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else BASE_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=APP_DIR / ".env", extra="ignore")

    app_name: str = "Chat multimodelo"
    data_dir: Path = APP_DIR / "data"
    default_model: str = ""
    demo_models: bool = False

    anthropic_api_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"

    hf_endpoint: str = "https://huggingface.co"
    llama_bin: str = ""
    local_context: int = 16384

    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
