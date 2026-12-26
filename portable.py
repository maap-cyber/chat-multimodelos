"""Arranque de la versión compilada. Lo usa compilar.py; no hace falta ejecutarlo a mano."""
import ctypes
import os
import socket
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from app.main import app

PORT = 8000


def is_running(port: int) -> bool:
    """Si ya hay un Chat multimodelo abierto en ese puerto."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}", timeout=2) as page:
            return b"<title>Chat multimodelo</title>" in page.read()
    except OSError:
        return False


def free_port() -> int:
    for port in (PORT, 0):  # 0: el sistema elige uno libre
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return s.getsockname()[1]
    raise SystemExit("No hay ningún puerto libre.")


def open_when_ready(url: str) -> None:
    for _ in range(120):
        try:
            urllib.request.urlopen(url, timeout=1).close()
        except OSError:
            time.sleep(0.5)
        else:
            webbrowser.open(url)
            return


def prepare_windows():
    kernel = ctypes.windll.kernel32
    # Que llama.cpp use sus propias librerías y no las que van dentro de esta app.
    kernel.SetDllDirectoryW(None)

    # Al cerrar la ventana con la X, Windows no avisa a Python: hay que parar aquí el motor.
    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)
    def on_close(event):
        services = getattr(app.state, "services", None)
        if event in (2, 5, 6) and services:  # cerrar ventana, cerrar sesión, apagar
            services.engine.stop()
        return 0

    kernel.SetConsoleCtrlHandler(on_close, True)
    return on_close  # si se pierde la referencia, Windows llamaría a una función borrada


if __name__ == "__main__":
    if is_running(PORT):
        webbrowser.open(f"http://127.0.0.1:{PORT}")
        raise SystemExit
    keep = prepare_windows() if os.name == "nt" else None
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    print(f"Chat multimodelo en {url}\nCierra esta ventana para salir.", flush=True)
    threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")