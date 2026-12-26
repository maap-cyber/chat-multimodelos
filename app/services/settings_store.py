"""Ajustes que se cambian desde la app: claves y modelos elegidos.

Se guardan en data/ajustes.json, legible solo por tu usuario (en Windows, con los
permisos de la carpeta). Las claves no están cifradas: no compartas ese archivo.
"""
import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)


class SettingsStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        try:
            loaded = json.loads(path.read_text("utf-8"))
            self._data: dict[str, dict] = loaded if isinstance(loaded, dict) else {}
            if not isinstance(loaded, dict):
                log.warning("ajustes.json no tiene el formato esperado; se empieza de cero.")
        except FileNotFoundError:
            self._data = {}
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            log.warning("No se ha podido leer ajustes.json; se empieza de cero.")
            self._data = {}

    def section(self, name: str) -> dict:
        return self._data.get(name, {})

    def update(self, name: str, **values) -> None:
        self._data[name] = {**self.section(name), **values}
        self._save()

    def remove(self, name: str) -> None:
        self._data.pop(name, None)
        self._save()

    def _save(self) -> None:
        temp = self._path.with_suffix(".tmp")
        # Se crea ya con permisos 600 y se sustituye de golpe: nunca queda a medias.
        with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=1)
        temp.replace(self._path)
