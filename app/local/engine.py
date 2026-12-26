"""Motor que ejecuta los modelos descargados: llama.cpp.

Se lanza como proceso aparte, con un solo modelo cargado cada vez para no agotar la
memoria, y se habla con él por HTTP en una dirección que solo existe en este equipo.
"""
import asyncio
import atexit
import logging
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx
from app.config import APP_DIR
from app.providers.base import ProviderError

log = logging.getLogger(__name__)
WINDOWS = os.name == "nt"
NO_WINDOW = subprocess.CREATE_NO_WINDOW if WINDOWS else 0
INSTALL_SH = "https://llama.app/install.sh"
INSTALL_PS1 = "https://llama.app/install.ps1"
START_TIMEOUT = 300
VISION = "mmproj.gguf"  # parte del modelo que entiende imágenes, junto al .gguf principal
INSTALL_TIMEOUT = 1200


class Engine:
    def __init__(self, data_dir: Path, context: int, binary: str = "") -> None:
        self._log_path = data_dir / "motor.log"
        self._context = context
        self._configured = binary
        self._process: subprocess.Popen | None = None
        self._model: Path | None = None
        self._vision = False  # si el modelo cargado entiende imágenes
        self._url = ""
        self._api_key = ""
        self._install: asyncio.Task | None = None
        self._install_error: str | None = None
        self.busy = asyncio.Lock()  # quien genera texto lo retiene
        atexit.register(self.stop)

    # ---------- Instalación ----------

    def command(self) -> list[str] | None:
        """Cómo se lanza el motor, o None si no está instalado."""
        home = Path.home()
        candidates = [
            self._configured,
            APP_DIR / "motor" / ("llama-server.exe" if WINDOWS else "llama-server"),
            shutil.which("llama-server"),
            home / ".local/bin/llama",
            home / ".llama-app/llama",
            Path(os.environ.get("LOCALAPPDATA", home)) / "Microsoft/WindowsApps/llama.exe",
            "/opt/homebrew/bin/llama-server",
            "/usr/local/bin/llama-server",
        ]
        for path in candidates:
            if path and Path(path).is_file():
                # El instalador oficial da un único programa, "llama", con subcomandos.
                command = [str(path)] if "server" in Path(path).name else [str(path), "serve"]
                # En pruebas el motor simulado es un .py: Windows no lo ejecuta solo.
                return [sys.executable, *command] if Path(path).suffix.lower() == ".py" else command
        return None

    def status(self) -> dict:
        installing = self._install is not None and not self._install.done()
        return {"installed": self.command() is not None, "installing": installing,
                "error": None if installing else self._install_error}

    def install(self) -> None:
        """Lanza el instalador oficial de llama.cpp si hace falta."""
        if self.command() or (self._install and not self._install.done()):
            return
        self._install_error = None
        self._install = asyncio.create_task(self._run_install())

    async def _run_install(self) -> None:
        script = None
        try:
            if WINDOWS:
                args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                        "-Command", f"irm {INSTALL_PS1} | iex"]
            else:
                async with httpx.AsyncClient(follow_redirects=True, timeout=60) as http:
                    response = await http.get(INSTALL_SH)
                    response.raise_for_status()
                with tempfile.NamedTemporaryFile("wb", suffix=".sh", delete=False) as f:
                    f.write(response.content)
                script = f.name
                args = ["sh", script]
            result = await asyncio.to_thread(
                subprocess.run, args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, timeout=INSTALL_TIMEOUT, creationflags=NO_WINDOW)
            if self.command() is None:
                log.error("Instalador de llama.cpp:\n%s", result.stdout.decode(errors="replace"))
                self._install_error = "El instalador no ha terminado bien."
        except httpx.HTTPError:
            self._install_error = "No se ha podido descargar el instalador."
        except (OSError, subprocess.SubprocessError):
            log.exception("Fallo al instalar llama.cpp")
            self._install_error = "No se ha podido ejecutar el instalador."
        finally:
            if script:
                os.unlink(script)

    # ---------- Ejecución ----------

    def is_loaded(self, model: Path) -> bool:
        return self._model == model and self._process is not None and self._process.poll() is None

    async def load(self, model: Path) -> tuple[str, str]:
        """Deja `model` listo y devuelve (url, clave). Llamar con `busy` retenido."""
        if not self.is_loaded(model) or self._vision != (model.parent / VISION).exists():
            command = self.command()
            if command is None:
                raise ProviderError("Falta el motor para modelos locales. Instálalo en «Modelos».")
            await asyncio.to_thread(self.stop)
            try:
                await self._start(command, model)
            except BaseException:  # incluye Detener mientras carga
                self.stop()
                raise
        return self._url, self._api_key

    async def _start(self, command: list[str], model: Path) -> None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self._url = f"http://127.0.0.1:{port}"
        self._api_key = secrets.token_urlsafe(24)
        args = [*command, "-m", str(model), "--host", "127.0.0.1", "--port", str(port),
                "-c", str(self._context), "-np", "1", "--no-webui"]
        self._vision = (model.parent / VISION).exists()
        if self._vision:
            args += ["--mmproj", str(model.parent / VISION)]
        with open(self._log_path, "wb") as output:
            try:
                self._process = subprocess.Popen(
                    args, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                    # La clave va por entorno para que no se vea en la lista de procesos.
                    env={**os.environ, "LLAMA_API_KEY": self._api_key}, creationflags=NO_WINDOW)
            except OSError as exc:
                raise ProviderError("No se puede ejecutar el motor local. Reinstálalo.") from exc
        self._model = model

        # trust_env=False: un proxy del sistema no debe interceptar esta conexión.
        async with httpx.AsyncClient(timeout=5, trust_env=False) as http:
            for _ in range(START_TIMEOUT * 2):
                if self._process.poll() is not None:
                    raise ProviderError(
                        "El modelo no ha podido cargarse. Puede que no quepa en la memoria; "
                        f"prueba uno más pequeño. Detalles en {self._log_path}")
                try:
                    if (await http.get(f"{self._url}/health")).status_code == 200:
                        return
                except httpx.HTTPError:
                    pass  # aún no escucha
                await asyncio.sleep(0.5)
        raise ProviderError("El modelo tarda demasiado en cargarse. Prueba uno más pequeño.")

    def stop(self) -> None:
        process, self._process, self._model = self._process, None, None
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
