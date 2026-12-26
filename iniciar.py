"""Prepara lo necesario la primera vez y abre la app: python iniciar.py"""
import hashlib
import os
import subprocess
import sys
import threading
import time
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
PORT = os.environ.get("PORT", "8000")
URL = f"http://127.0.0.1:{PORT}"


def prepare() -> None:
    requirements = ROOT / "requirements.txt"
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest()
    marker = VENV / "requisitos.sha256"
    if PYTHON.exists() and marker.exists() and marker.read_text() == digest:
        return
    print("Preparando la app. Solo tarda la primera vez…")
    if not PYTHON.exists():
        venv.create(VENV, with_pip=True)
    subprocess.check_call([str(PYTHON), "-m", "pip", "install", "-q", "-r", str(requirements)])
    marker.write_text(digest)


def open_when_ready() -> None:
    for _ in range(60):
        try:
            urllib.request.urlopen(URL, timeout=1).close()
        except OSError:
            time.sleep(0.5)
        else:
            webbrowser.open(URL)
            return


if __name__ == "__main__":
    if sys.version_info < (3, 10):
        sys.exit("Necesitas Python 3.10 o posterior.")
    prepare()
    print(f"Chat multimodelo en {URL} (Ctrl+C para cerrarlo)")
    threading.Thread(target=open_when_ready, daemon=True).start()
    server = subprocess.Popen(
        [str(PYTHON), "-m", "uvicorn", "app.main:app", "--port", PORT, "--log-level", "warning"],
        cwd=ROOT)
    while server.poll() is None:
        try:
            server.wait()
        except KeyboardInterrupt:
            print("Cerrando…")  # el servidor también recibe Ctrl+C y cierra el motor local
    sys.exit(0 if server.returncode in (0, 130, -2) else server.returncode)
