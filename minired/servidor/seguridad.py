"""Seguridad del servidor local.

El backend corre como root y ofrece terminales: ninguna página web ajena debe
poder usarlo. Por eso:

- escucha en 127.0.0.1 (en modo alojado, la IP privada que se indique, detrás de un proxy HTTPS);
- exige el Host esperado (frena el DNS rebinding); las cabeceras X-Forwarded-* no se usan
  para nada: las pone quien quiera;
- la API REST pide el token en `Authorization: Bearer <token>`; si llega un
  Origin, tiene que ser el nuestro. No hay CORS: el navegador no deja que otra
  página mande esa cabecera;
- los WebSocket (a los que el navegador no les aplica CORS) exigen Origin
  propio y el token como subprotocolo `token.<token>`.
"""

import re
import secrets
import time
from dataclasses import dataclass, field
from ipaddress import IPv4Address

from starlette.responses import PlainTextResponse

from ..i18n import t

SUBPROTOCOLO = 'minired'


def nuevo_token():
    return secrets.token_urlsafe(32)


# Los mismos caracteres que la interfaz acepta en #token=… (base64 para URL).
TOKEN_RE = re.compile(r'^[A-Za-z0-9_-]{32,512}$')
# nombre[:puerto], como llega en la cabecera Host.
HOST_RE = re.compile(r'^[a-z0-9]([a-z0-9.-]{0,252})(:[0-9]{1,5})?$')


def token_de_entorno(variable, entorno):
    """Token que entrega quien arranca la VM (el portal), en vez de uno generado aquí."""
    valor = entorno.get(variable, '')
    if not valor:
        raise ValueError(t('la variable de entorno %s no existe o está vacía') % variable)
    if not TOKEN_RE.match(valor):
        raise ValueError(t('el token de %s debe tener al menos 32 caracteres (letras, números, "-" o "_")')
                         % variable)
    return valor


def direccion_escucha(texto):
    """IPv4 donde escuchar; devuelve (ip, es_loopback)."""
    try:
        ip = IPv4Address(texto)
    except ValueError:
        raise ValueError(t('%s no es una dirección IPv4 válida') % texto) from None
    return str(ip), ip.is_loopback


def host_permitido(texto):
    host = texto.strip().lower()
    if not HOST_RE.match(host):
        raise ValueError(t('host inválido: %s') % texto)
    return host


@dataclass
class Config:
    puerto: int
    token: str
    origenes_extra: list = field(default_factory=list)
    hosts_extra: list = field(default_factory=list)
    vence: int | None = None             # epoch en segundos; None = sin vencimiento
    reloj: object = field(default=time.time, repr=False, compare=False)   # las pruebas lo congelan

    @property
    def origenes(self):
        return {'http://127.0.0.1:%d' % self.puerto, 'http://localhost:%d' % self.puerto,
                *self.origenes_extra}

    @property
    def hosts(self):
        return {'127.0.0.1:%d' % self.puerto, 'localhost:%d' % self.puerto, *self.hosts_extra}

    def vencida(self):
        return self.vence is not None and self.reloj() >= self.vence

    def token_valido(self, candidato):
        return bool(candidato) and secrets.compare_digest(candidato.encode(), self.token.encode())


def _cabeceras(scope):
    return {k.decode('latin-1').lower(): v.decode('latin-1') for k, v in scope.get('headers', [])}


def token_de_subprotocolos(valor):
    for parte in (valor or '').split(','):
        parte = parte.strip()
        if parte.startswith('token.'):
            return parte[len('token.'):]
    return None


class MiddlewareSeguridad:
    def __init__(self, app, config):
        self.app = app
        self.config = config

    async def __call__(self, scope, receive, send):
        if scope['type'] not in ('http', 'websocket'):
            return await self.app(scope, receive, send)
        cab = _cabeceras(scope)
        motivo = self._rechazo(scope, cab)
        if motivo is None:
            return await self.app(scope, receive, send)
        if scope['type'] == 'websocket':
            await receive()      # websocket.connect
            await send({'type': 'websocket.close', 'code': 4403, 'reason': motivo})
            return
        resp = PlainTextResponse(motivo, status_code=401 if 'token' in motivo else 403)
        await resp(scope, receive, send)

    def _rechazo(self, scope, cab):
        if (cab.get('host') or '').lower() not in self.config.hosts:
            return 'host no permitido'
        origen = cab.get('origin')
        ruta = scope.get('path', '')
        if scope['type'] == 'websocket':
            if origen not in self.config.origenes:
                return 'origen no permitido'
            if not self.config.token_valido(token_de_subprotocolos(cab.get('sec-websocket-protocol'))):
                return 'token inválido'
            return None
        if origen is not None and origen not in self.config.origenes:
            return 'origen no permitido'
        if ruta.startswith('/api/'):
            auth = cab.get('authorization', '')
            if not auth.startswith('Bearer ') or not self.config.token_valido(auth[len('Bearer '):]):
                return 'falta el token o es inválido'
        return None


CABECERAS_SEGURIDAD = {
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'no-referrer',
    'X-Frame-Options': 'DENY',
    'Cache-Control': 'no-store',
}


def politica_contenido(config):
    # 'self' ya cubre ws/wss del mismo origen en los navegadores actuales (CSP nivel 3); se
    # nombran igual para los anteriores. Con un proxy HTTPS delante la página llega por https y
    # el WebSocket va por wss al mismo nombre.
    ws = ' '.join(['ws://%s' % h for h in sorted(config.hosts)]
                  + ['wss://%s' % h for h in sorted(config.hosts_extra)])
    return ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' %s; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'none'" % ws)
