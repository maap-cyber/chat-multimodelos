"""Crea la versión portable en portable/chat-multimodelo: python compilar.py

Ejecútalo con el entorno virtual activado. Si ya existe una versión anterior, solo
cambia el programa: conserva data/, motor/ y .env.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
OUTPUT = ROOT / "portable" / "chat-multimodelo"
PROGRAM = "chat-multimodelo.exe" if os.name == "nt" else "chat-multimodelo"


def main() -> None:
    if sys.prefix == sys.base_prefix:
        sys.exit("Activa antes el entorno virtual: .\\.venv\\Scripts\\Activate.ps1")
    pip = [sys.executable, "-m", "pip", "install", "-q"]
    subprocess.check_call([*pip, "-r", str(ROOT / "requirements.txt"), "pyinstaller>=6.22"])

    print("Compilando. Puede tardar unos minutos…")
    subprocess.check_call([
        sys.executable, "-m", "PyInstaller", str(ROOT / "portable.py"),
        "--name", "chat-multimodelo", "--onedir", "--console", "--noconfirm", "--clean",
        "--log-level", "WARN",
        "--add-data", f"{ROOT / 'app' / 'static'}{os.pathsep}app/static",
        "--collect-all", "pypdfium2", "--collect-all", "pypdfium2_raw",
        "--distpath", str(BUILD / "salida"), "--workpath", str(BUILD / "trabajo"),
        "--specpath", str(BUILD),
    ], cwd=ROOT)

    OUTPUT.mkdir(parents=True, exist_ok=True)
    try:
        # Primero el programa: si está abierto, Windows lo impide y no se toca nada más.
        (OUTPUT / PROGRAM).unlink(missing_ok=True)
        if (OUTPUT / "_internal").exists():
            shutil.rmtree(OUTPUT / "_internal")
    except PermissionError:
        sys.exit("No se puede sustituir la versión anterior. Cierra Chat multimodelo y repite.")
    shutil.copytree(BUILD / "salida" / "chat-multimodelo", OUTPUT, dirs_exist_ok=True)
    (OUTPUT / "motor").mkdir(exist_ok=True)
    print(f"Listo: {OUTPUT / PROGRAM}")


if __name__ == "__main__":
    main()
