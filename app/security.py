"""Impide que otras webs abiertas en el navegador usen la app (y tus claves)."""
from urllib.parse import urlsplit

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOCAL = {"localhost", "127.0.0.1", "::1"}


class LocalOnly:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            host = headers.get(b"host", b"").decode("latin-1")
            origin = headers.get(b"origin", b"").decode("latin-1")
            if urlsplit(f"//{host}").hostname not in LOCAL or (
                    origin and urlsplit(origin).netloc != host):
                await PlainTextResponse("Acceso no permitido", 403)(scope, receive, send)
                return
        await self.app(scope, receive, send)
