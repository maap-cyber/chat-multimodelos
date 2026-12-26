"""Búsqueda y descarga de modelos GGUF de Hugging Face.

Cada modelo ocupa data/modelos/<autor>/<repositorio>/: el .gguf, un .json con sus
datos y, mientras se descarga, un .part que permite reanudar.
"""
import asyncio
import hashlib
import json
import logging
import re
import shutil
from pathlib import Path

import httpx

from app.local.catalog import CATALOG, CATEGORIES
from app.providers.base import ProviderError
from app.local.engine import VISION

log = logging.getLogger(__name__)
GB = 1000**3
REPO = re.compile(r"^[A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*$")
FILE = re.compile(r"^(?:[A-Za-z0-9][\w.-]*/)*[A-Za-z0-9][\w.+-]*\.gguf$")
SKIP = re.compile(r"mmproj|imatrix|-of-\d+|\bmtp\b|draft", re.I)  # no son un modelo completo
# Compresiones por orden de preferencia (calidad frente a tamaño).
QUANTS = ["Q4_K_M", "UD-Q4_K_XL", "mxfp4", "Q4_K_S", "Q4_0", "Q5_K_M", "Q8_0"]
TEXT_TASKS = {None, "text-generation", "image-text-to-text", "any-to-any"}


def choose_file(entries: list[dict]) -> dict | None:
    files = [e for e in entries
             if e.get("type") == "file" and FILE.match(e["path"]) and not SKIP.search(e["path"])]
    for quant in QUANTS:
        for entry in files:
            if quant.lower() in entry["path"].lower():
                return entry
    return None


def choose_vision(entries: list[dict]) -> dict | None:
    """La parte que entiende imágenes, si el repositorio la tiene."""
    files = [e for e in entries if e.get("type") == "file" and FILE.match(e["path"])
             and "mmproj" in e["path"].lower()]
    for pattern in (r"(?<!b)f16", r"q8_0", r"bf16", r"f32"):
        for entry in files:
            if re.search(pattern, entry["path"], re.I):
                return entry
    return files[0] if files else None

class ModelLibrary:
    def __init__(self, folder: Path, endpoint: str) -> None:
        self.folder = folder
        self.folder.mkdir(parents=True, exist_ok=True)
        self._http = httpx.AsyncClient(
            base_url=endpoint, follow_redirects=True, timeout=httpx.Timeout(30, read=60))
        self._tasks: dict[str, asyncio.Task] = {}
        self._progress: dict[str, dict] = {}  # estado de las descargas de esta sesión

    async def close(self) -> None:
        for task in self._tasks.values():
            task.cancel()
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)
        await self._http.aclose()

    # ---------- Consulta ----------

    def items(self) -> list[dict]:
        """Modelos descargados, en curso o a medias."""
        items = []
        for meta_path in sorted(self.folder.glob("**/*.gguf.json")):
            meta = json.loads(meta_path.read_text("utf-8"))
            final = meta_path.with_suffix("")
            part = final.with_name(final.name + ".part")
            if final.exists():
                state = {"state": "ready", "done": meta["size"],
                         "vision": (final.parent / VISION).exists(),
                         "adding_vision": meta["repo"] in self._tasks,
                         "error": self._progress.get(meta["repo"], {}).get("error")}
            else:
                state = self._progress.get(meta["repo"]) or {"state": "paused"}
                state = {**state, "done": part.stat().st_size if part.exists() else 0}
            items.append({**meta, **state})
        return items

    def path_of(self, repo: str) -> Path | None:
        item = next((i for i in self.items() if i["repo"] == repo and i["state"] == "ready"), None)
        return self.folder / repo / item["file"] if item else None


    async def search(self, query: str, category: str) -> list[dict]:
        """Modelos más descargados de una categoría, con su ficha resumida."""
        kind = CATEGORIES[category]
        params = {"sort": "downloads", "limit": 15, "expand": [
            "downloads", "likes", "lastModified", "pipeline_tag", "tags", "gated",
            "cardData", "gguf", "safetensors"]}
        if text := query or kind.get("search"):
            params["search"] = text
        if kind["task"]:
            params["pipeline_tag"] = kind["task"]
        if kind["runs"]:
            params["filter"] = "gguf"
        found = [m for m in await self._get_json("/api/models", params=params) if REPO.match(m["id"])]
        if not kind["runs"]:
            return [_summary(m, None) for m in found]

        # Los que la app puede ejecutar deben ser de acceso libre y tener un archivo utilizable.
        found = [m for m in found if not m.get("gated") and m.get("pipeline_tag") in TEXT_TASKS]
        files = await asyncio.gather(*(self._find_file(m["id"]) for m in found), return_exceptions=True)
        return [_summary(m, f) for m, f in zip(found, files) if isinstance(f, dict)]

    async def _find_file(self, repo: str) -> dict:
        entry = choose_file(await self._tree(repo))
        if entry is None:
            raise ProviderError("Ese repositorio no tiene un archivo compatible.")
        return entry

    async def _tree(self, repo: str) -> list:
        return await self._get_json(f"/api/models/{repo}/tree/main", params={"recursive": True})

    async def _get_json(self, url: str, **kwargs) -> list:
        try:
            response = await self._http.get(url, **kwargs)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            raise _http_error(exc.response.status_code) from exc
        except httpx.HTTPError as exc:
            raise ProviderError("No se puede conectar con Hugging Face. Comprueba tu conexión.") from exc

    # ---------- Descarga ----------

    async def start(self, repo: str) -> None:
        """Empieza o reanuda una descarga. Falla ya si no hay archivo, red o espacio."""
        if not REPO.match(repo):
            raise ProviderError("El nombre del repositorio no es válido.")
        if repo in self._tasks:
            return
        entry = await self._find_file(repo)
        vision = choose_vision(await self._tree(repo))
        if repo in self._tasks:  # otra pestaña se ha adelantado
            return
        files = []
        pending = 0
        # Primero la parte de imágenes: así, cuando aparece como listo, está completo.
        if vision and not (self.folder / repo / VISION).exists():
            files.append((vision, self.folder / repo / VISION))
            pending += vision["size"]
        if self.path_of(repo) is None:
            files.append((entry, self._prepare(repo, entry, extra=pending)[0]))
        elif pending:
            self._ensure_space(pending)
            (self.folder / repo).mkdir(parents=True, exist_ok=True)
        if not files:
            raise ProviderError("Este modelo no tiene una parte para entender imágenes.")
        self._progress[repo] = {"state": "downloading"}
        task = asyncio.create_task(self._run(repo, files))
        self._tasks[repo] = task
        task.add_done_callback(lambda _: self._tasks.pop(repo, None))

    async def pause(self, repo: str) -> None:
        if task := self._tasks.get(repo):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def delete(self, repo: str) -> None:
        if not REPO.match(repo):
            raise ProviderError("El nombre del repositorio no es válido.")
        await self.pause(repo)
        self._progress.pop(repo, None)
        await asyncio.to_thread(shutil.rmtree, self.folder / repo, ignore_errors=True)

    async def _run(self, repo: str, files: list[tuple[dict, Path]]) -> None:
        try:
            for entry, final in files:
                self._progress[repo] = {"state": "downloading"}
                await self._download(repo, entry, final, final.with_name(final.name + ".part"))
            self._progress.pop(repo, None)
        except asyncio.CancelledError:
            self._progress[repo] = {"state": "paused"}
            raise
        except ProviderError as exc:
            self._progress[repo] = {"state": "error", "error": str(exc)}
        except httpx.HTTPError:
            self._progress[repo] = {"state": "error", "error": "Se ha cortado la conexión. Puedes reanudar."}
        except Exception:
            log.exception("Fallo al descargar %s", repo)
            self._progress[repo] = {"state": "error", "error": "No se ha podido guardar el modelo."}

    def _prepare(self, repo: str, entry: dict, extra: int = 0) -> tuple[Path, Path]:
        """Comprueba el espacio y anota qué se va a descargar."""
        size, sha256 = entry["size"], (entry.get("lfs") or {}).get("oid")
        folder = self.folder / repo
        final = folder / entry["path"]
        part = final.with_name(final.name + ".part")
        meta_path = final.with_name(final.name + ".json")

        # Si el autor ha publicado otra versión, lo descargado a medias no sirve.
        if part.exists():
            old = json.loads(meta_path.read_text("utf-8")) if meta_path.exists() else {}
            if old.get("sha256") != sha256 or part.stat().st_size > size:
                part.unlink()
        done = part.stat().st_size if part.exists() else 0
        self._ensure_space(size - done + extra)

        folder.mkdir(parents=True, exist_ok=True)
        final.parent.mkdir(parents=True, exist_ok=True)
        name = next((c["name"] for c in CATALOG if c["repo"] == repo),
                    repo.split("/")[1].removesuffix("-GGUF"))
        meta_path.write_text(json.dumps({
            "repo": repo, "name": name, "file": entry["path"], "size": size, "sha256": sha256,
        }), "utf-8")
        return final, part

    def _ensure_space(self, needed: int) -> None:
        if shutil.disk_usage(self.folder).free < needed + GB:
            raise ProviderError(f"No hay espacio en disco: hacen falta {needed / GB:.1f} GB y 1 GB de margen.")

    async def _download(self, repo: str, entry: dict, final: Path, part: Path) -> None:
        size, sha256 = entry["size"], (entry.get("lfs") or {}).get("oid")
        done = part.stat().st_size if part.exists() else 0
        final.parent.mkdir(parents=True, exist_ok=True)
        if done < size:
            headers = {"Range": f"bytes={done}-"} if done else {}
            async with self._http.stream(
                    "GET", f"/{repo}/resolve/main/{entry['path']}", headers=headers) as response:
                if response.status_code not in (200, 206):
                    raise _http_error(response.status_code)
                # Con 200 el servidor ha ignorado Range y envía el archivo entero.
                with open(part, "ab" if response.status_code == 206 else "wb") as f:
                    async for chunk in response.aiter_bytes(1 << 20):
                        f.write(chunk)

        self._progress[repo] = {"state": "verifying"}
        if part.stat().st_size != size or (sha256 and await asyncio.to_thread(_sha256, part) != sha256):
            part.unlink()
            raise ProviderError("El archivo ha llegado dañado y se ha descartado. Descárgalo de nuevo.")
        part.replace(final)

def _summary(model: dict, file: dict | None) -> dict:
    """Lo que enseña el buscador de un modelo. `file` es None si la app no lo ejecuta."""
    card = model.get("cardData") or {}
    gguf = model.get("gguf") or {}
    languages = card.get("language") or []
    author, name = model["id"].split("/")
    return {
        "repo": model["id"], "name": name.removesuffix("-GGUF"), "author": author,
        "runs": file is not None, "gb": round(file["size"] / GB, 1) if file else None,
        "license": next((t.removeprefix("license:") for t in model.get("tags", [])
                         if t.startswith("license:")), "sin indicar"),
        "params": gguf.get("total") or (model.get("safetensors") or {}).get("total"),
        "context": gguf.get("context_length"),
        "languages": [languages] if isinstance(languages, str) else languages,
        "downloads": model.get("downloads", 0), "likes": model.get("likes", 0),
        "updated": model.get("lastModified"),
}


def _http_error(status: int) -> ProviderError:
    if status in (401, 403):
        return ProviderError("Este modelo no es de acceso libre: su autor pide registrarse en Hugging Face.")
    if status == 404:
        return ProviderError("Ese modelo ya no está en Hugging Face.")
    return ProviderError(f"Hugging Face ha respondido con un error {status}. Reinténtalo en unos minutos.")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()
