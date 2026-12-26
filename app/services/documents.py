"""Archivos adjuntos: se convierten en texto o en imágenes que un modelo pueda leer.

Cada adjunto ocupa data/adjuntos/<id>/: datos.json y, según el caso, texto.txt o
las imágenes 0.jpg, 1.jpg… El archivo original no se guarda.
"""
import base64
import io
import json
import re
import shutil
import threading
from pathlib import Path

import pypdfium2
from PIL import Image, ImageOps

from app.providers.base import ProviderError
from app.schemas import Attachment

MAX_BYTES = 25 * 1000**2
MAX_TEXT = 200_000  # caracteres
MAX_PAGES = 10  # páginas de un PDF escaneado, que se leen como imágenes
MAX_SIDE = 1568  # píxeles: más grande no mejora la lectura y cuesta más
IMAGE_TOKENS = 1000  # estimación por imagen redimensionada
IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
TEXTS = {".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html", ".log", ".yaml", ".yml",
         ".py", ".js", ".ts", ".css", ".sql", ".java", ".c", ".cpp", ".sh"}
ID = re.compile(r"^[0-9a-f]{32}$")


class DocumentStore:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.folder.mkdir(parents=True, exist_ok=True)
        self._pdf_lock = threading.Lock()  # PDFium solo admite un hilo a la vez

    def save(self, name: str, data: bytes) -> Attachment:
        """Convierte y guarda un archivo. Lanza ProviderError si no se puede leer."""
        name = re.split(r"[\\/]", name)[-1][:120] or "archivo"
        extension = Path(name).suffix.lower()
        text, images, note = "", [], ""
        try:
            if extension in IMAGES:
                with Image.open(io.BytesIO(data)) as image:
                    images = [_jpeg(image)]
            elif extension == ".pdf":
                with self._pdf_lock:
                    text, images, note = _read_pdf(data)
            elif extension in TEXTS:
                text = _decode(data)
            else:
                raise ProviderError("Ese formato no se puede leer. Usa imágenes, PDF o archivos de texto; "
                                    "los de Word o Excel, expórtalos antes a PDF.")
        except (OSError, ValueError, Image.DecompressionBombError, pypdfium2.PdfiumError) as exc:
            raise ProviderError(f"No se ha podido leer «{name}». Puede estar dañado o tener contraseña.") from exc
        if not images and not text.strip():
            raise ProviderError(f"«{name}» está vacío.")
        if len(text) > MAX_TEXT:
            text, note = text[:MAX_TEXT], "Es muy largo: solo se leerá el principio."

        attachment = Attachment(
            name=name, kind="image" if images else "text", note=note,
            tokens=_tokens(text, images))
        folder = self.folder / attachment.id
        folder.mkdir()
        if text:
            (folder / "texto.txt").write_text(text, "utf-8")
        for i, image in enumerate(images):
            (folder / f"{i}.jpg").write_bytes(image)
        (folder / "datos.json").write_text(attachment.model_dump_json(), "utf-8")
        return attachment

    def get(self, attachment_id: str) -> Attachment | None:
        path = self.folder / attachment_id / "datos.json"
        if not ID.match(attachment_id) or not path.exists():
            return None
        return Attachment(**json.loads(path.read_text("utf-8")))

    def preview(self, attachment_id: str) -> Path | None:
        path = self.folder / attachment_id / "0.jpg"
        return path if ID.match(attachment_id) and path.exists() else None

    def delete(self, attachment_id: str) -> None:
        if ID.match(attachment_id):
            shutil.rmtree(self.folder / attachment_id, ignore_errors=True)

    def discard_unused(self, used: set[str]) -> None:
        """Borra adjuntos que no pertenecen a ninguna conversación ni proyecto."""
        for folder in self.folder.iterdir():
            if folder.is_dir() and ID.match(folder.name) and folder.name not in used:
                shutil.rmtree(folder, ignore_errors=True)

    def contents(self, attachments: list[Attachment]) -> tuple[str, list[str]]:
        """Texto de los documentos e imágenes en base64, listos para el modelo."""
        texts, images = [], []
        for a in attachments:
            folder = self.folder / a.id
            if a.kind == "text" and (folder / "texto.txt").exists():
                text = (folder / "texto.txt").read_text("utf-8")
                texts.append(f"--- Documento: {a.name} ---\n{text}\n--- Fin de {a.name} ---")
            for path in sorted(folder.glob("*.jpg"), key=lambda p: int(p.stem)):
                images.append(base64.b64encode(path.read_bytes()).decode())
        return "\n\n".join(texts), images


def _tokens(text: str, images: list[bytes]) -> int:
    """Aproximación: unos 4 caracteres por token, más un coste fijo por imagen."""
    return (max(1, (len(text) + 3) // 4) if text else 0) + IMAGE_TOKENS * len(images)


def _jpeg(image: Image.Image) -> bytes:
    image = ImageOps.exif_transpose(image)  # las fotos del móvil vienen giradas
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    rgba = image.convert("RGBA")
    page = Image.new("RGB", rgba.size, "white")  # lo transparente pasa a blanco, no a negro
    page.paste(rgba, mask=rgba.getchannel("A"))
    out = io.BytesIO()
    page.save(out, "JPEG", quality=90)
    return out.getvalue()


def _read_pdf(data: bytes) -> tuple[str, list[bytes], str]:
    """Usa el texto del PDF; si apenas tiene, es un escaneo y se leen sus páginas."""
    pdf = pypdfium2.PdfDocument(data)
    try:
        pages = [page.get_textpage().get_text_bounded() for page in pdf]
        if sum(len(p.strip()) for p in pages) >= 30 * len(pages):
            return "\n\n".join(f"[Página {i}]\n{p}" for i, p in enumerate(pages, 1)), [], ""
        images = []
        for i in range(min(len(pdf), MAX_PAGES)):
            page = pdf[i]
            images.append(_jpeg(page.render(scale=MAX_SIDE / max(page.get_size())).to_pil()))
        note = f"Solo se leerán las {MAX_PAGES} primeras páginas." if len(pdf) > MAX_PAGES else ""
        return "", images, note
    finally:
        pdf.close()


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")