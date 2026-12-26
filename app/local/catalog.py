"""Modelos gratuitos recomendados de Hugging Face, de menor a mayor.

`gb` es orientativo: el tamaño y el archivo exactos se consultan al descargar.
"""
CATALOG = [
    {"repo": "LiquidAI/LFM3-1.7B-GGUF", "name": "LFM3 1.7B", "gb": 1.1,
     "description": "El más ligero. Para equipos modestos",
     "license": "LFM Open (comercial si facturas menos de 10 M$)"},
    {"repo": "unsloth/Qwen3.5-4B-GGUF", "name": "Qwen3.5 4B", "gb": 2.7,
     "description": "Buen equilibrio y muchos idiomas", "license": "Apache 2.0"},
    {"repo": "unsloth/gemma-4-E4B-it-GGUF", "name": "Gemma 4 E4B", "gb": 5.0,
     "description": "De Google, para uso general", "license": "Apache 2.0"},
    {"repo": "unsloth/Qwen3.5-9B-GGUF", "name": "Qwen3.5 9B", "gb": 5.7,
     "description": "El más capaz para un portátil de 16 GB", "license": "Apache 2.0"},
    {"repo": "ggml-org/gpt-oss-20b-GGUF", "name": "gpt-oss 20B", "gb": 12.1,
     "description": "El modelo abierto de OpenAI. Para equipos potentes", "license": "Apache 2.0"},
]

# Categorías del buscador. "task" es la etiqueta oficial de Hugging Face; sin ella se
# busca por nombre. "runs" indica si la app sabe ejecutar hoy esos modelos.
CATEGORIES = {
    "chat": {"name": "Conversación", "task": None, "runs": True},
    "vision": {"name": "Leer imágenes y documentos", "task": "image-text-to-text", "runs": True,
                              "note": "Al descargarlos podrás adjuntar imágenes y documentos escaneados."},
    "ocr": {"name": "Extraer texto de imágenes (OCR)", "task": "image-to-text", "runs": False},
    "image": {"name": "Generar imágenes", "task": "text-to-image", "runs": False},
    "faces": {"name": "Reconocimiento facial", "task": None, "search": "face recognition", "runs": False},
    "objects": {"name": "Detectar objetos", "task": "object-detection", "runs": False},
    "transcribe": {"name": "Transcribir audio", "task": "automatic-speech-recognition", "runs": False},
    "voice": {"name": "Leer texto en voz alta", "task": "text-to-speech", "runs": False},
}


def fit(size_gb: float, ram_gb: float) -> str:
    """Cómo irá en un equipo con esa memoria: "bien", "justo" o "no cabe"."""
    if size_gb <= ram_gb * 0.5:
        return "bien"
    return "justo" if size_gb + 2 <= ram_gb else "no cabe"
