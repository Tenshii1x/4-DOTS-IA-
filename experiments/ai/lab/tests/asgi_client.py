"""Cliente ASGI mínimo para las pruebas del laboratorio: SIN TestClient, SIN hilos y SIN red.

Alimenta la aplicación directamente con `receive`/`send` dentro de `asyncio.run`, y deja una traza de lo que la
aplicación leyó (`Traza`). Así las pruebas pueden demostrar el rechazo TEMPRANO (cuántas veces y cuántos bytes
leyó la app) y simular lo que `TestClient` no permite: Content-Length ausente o falso, cuerpo fragmentado y
desconexiones a mitad de la petición. `httpx` solo se usa para CODIFICAR la petición (json/data/files).
"""

import asyncio
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

_SIN_CAMBIO = object()


class Respuesta:
    def __init__(self, status_code: int | None, headers: httpx.Headers, content: bytes):
        self.status_code, self.headers, self.content = status_code, headers, content

    @property
    def text(self) -> str:
        return self.content.decode()

    def json(self):
        import json

        return json.loads(self.content)


@dataclass
class Traza:
    receive_llamadas: int = 0
    bytes_entregados: int = 0
    chunks_entregados: int = 0
    chunks_totales: int = 0
    inicios_de_respuesta: int = 0
    app_error: BaseException | None = None
    mensajes: list = field(default_factory=list)


class ClienteASGI:
    def __init__(self, app):
        self.app = app
        self.traza = Traza()

    def get(self, url, **kw):
        return self.solicitar("GET", url, **kw)

    def post(self, url, **kw):
        return self.solicitar("POST", url, **kw)

    def solicitar(self, method, url, *, headers=None, json=None, data=None, files=None, content=None,
                  chunks=None, content_length=_SIN_CAMBIO, desconectar_tras=None, bloquear_tras=None) -> Respuesta:
        """chunks: tamaño de fragmento en bytes (o lista de bytes) en que se entrega el cuerpo.
        content_length: None quita la cabecera; un entero la falsea; sin indicar, la correcta.
        desconectar_tras: número de fragmentos tras los cuales el cliente se desconecta.
        bloquear_tras: tras N fragmentos el cliente deja de enviar (sin cerrar): simula un cliente lento."""
        peticion = httpx.Request(method, "http://testserver" + url, headers=headers, json=json, data=data,
                                 files=files, content=content)
        cuerpo = peticion.read()
        cabeceras = httpx.Headers(peticion.headers)
        cabeceras.pop("host", None)
        if content_length is None:
            cabeceras.pop("content-length", None)
        elif content_length is not _SIN_CAMBIO:
            cabeceras["content-length"] = str(content_length)
        if isinstance(chunks, int):
            partes = [cuerpo[i:i + chunks] for i in range(0, len(cuerpo), chunks)] or [b""]
        elif chunks:
            partes = list(chunks)
        else:
            partes = [cuerpo]

        partes_url = urlsplit(url)
        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
            "path": partes_url.path, "raw_path": partes_url.path.encode(), "query_string": partes_url.query.encode(),
            "root_path": "", "client": ("testclient", 50000), "server": ("testserver", 80),
            "headers": [(k.lower().encode(), v.encode()) for k, v in cabeceras.items()],
        }
        self.traza = Traza(chunks_totales=len(partes))
        return asyncio.run(self._ejecutar(scope, partes, desconectar_tras, bloquear_tras))

    async def _ejecutar(self, scope, partes, desconectar_tras, bloquear_tras=None) -> Respuesta:
        traza, indice = self.traza, 0

        async def receive():
            nonlocal indice
            traza.receive_llamadas += 1
            if bloquear_tras is not None and indice >= bloquear_tras:
                await asyncio.sleep(3600)  # el cliente no envía más ni se desconecta
            if indice >= len(partes) or (desconectar_tras is not None and indice >= desconectar_tras):
                return {"type": "http.disconnect"}
            chunk = partes[indice]
            indice += 1
            traza.chunks_entregados += 1
            traza.bytes_entregados += len(chunk)
            return {"type": "http.request", "body": chunk, "more_body": indice < len(partes)}

        async def send(mensaje):
            traza.mensajes.append(mensaje)
            if mensaje["type"] == "http.response.start":
                traza.inicios_de_respuesta += 1

        try:
            await self.app(scope, receive, send)
        except BaseException as exc:  # se guarda para que las pruebas afirmen que NO hubo excepciones ASGI
            traza.app_error = exc

        inicio = next((m for m in traza.mensajes if m["type"] == "http.response.start"), None)
        cuerpo = b"".join(m.get("body", b"") for m in traza.mensajes if m["type"] == "http.response.body")
        if inicio is None:
            return Respuesta(None, httpx.Headers(), cuerpo)
        cab = httpx.Headers([(k.decode(), v.decode()) for k, v in inicio["headers"]])
        return Respuesta(inicio["status"], cab, cuerpo)
