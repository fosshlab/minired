"""Aplicación FastAPI: API REST, WebSocket de eventos y de terminal, y la interfaz compilada."""

import asyncio
import contextlib
import json
import os
import tempfile
from ipaddress import IPv4Address, IPv4Interface
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, Path, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from ..captura.disector import ErrorDisector
from ..i18n import N_, fijar, t
from ..modelo.topologia import ID_RE, Lab, PduSimple
from ..runtime.controlador import ACTIVA, INICIANDO, Conflicto
from .seguridad import (CABECERAS_SEGURIDAD, SUBPROTOCOLO, MiddlewareSeguridad,
                        politica_contenido)

DIST = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'gui', 'dist')

# Cuerpo máximo de un pedido: un laboratorio completo ocupa unas decenas de KB.
MAX_CUERPO = 1 << 20
# Cada cuánto se mira el reloj esperando el vencimiento de la sesión (el reloj de la VM puede
# corregirse mientras tanto, así que no se duerme de una hasta el final).
REVISION_VENCIMIENTO = 30
# Métodos que no cambian nada: siguen andando después del vencimiento (la interfaz ve el estado).
METODOS_LECTURA = ('GET', 'HEAD', 'OPTIONS')
# Entrada de una terminal esperando que el proceso la lea. Si se llena (un proceso que no lee
# stdin y un pegado grande), lo que sigue se descarta con un aviso en la misma terminal.
MAX_ENTRADA_PTY = 64 * 1024

MENSAJES = {
    'string_pattern_mismatch': N_('formato inválido'),
    'ip_v4_interface': N_('no es una IPv4 con prefijo válida'),
    'ip_v4_address': N_('no es una dirección IPv4 válida'),
    'ip_v4_network': N_('no es una red IPv4 válida (por ejemplo 10.1.0.0/24, sin bits de host)'),
    'greater_than_equal': N_('valor demasiado chico'),
    'finite_number': N_('no es un número finito'),
    'less_than_equal': N_('valor demasiado grande'),
    'int_parsing': N_('no es un número entero'),
    'bool_parsing': N_('no es sí/no'),
    'extra_forbidden': N_('campo no permitido'),
    'missing': N_('falta este dato'),
    'too_long': N_('demasiados elementos'),
    'literal_error': N_('valor no permitido'),
    'enum': N_('tipo no permitido'),
}


def errores_en_espanol(exc, datos=None):
    errores = []
    for e in exc.errors():
        if e['type'] == 'value_error':
            msg = str(e.get('ctx', {}).get('error', e['msg']))
        else:
            msg = t(MENSAJES.get(e['type'], e['msg']))
        loc = list(e['loc'])
        lugar = _lugar(loc, datos)
        errores.extend(m for m in ([('%s: %s' % (lugar, msg)) if lugar else msg]) if m)
    # un error de coherencia trae varios separados por "; "
    return [parte for err in errores for parte in err.split('; ')]


def _lugar(loc, datos):
    if not loc:
        return ''
    if isinstance(datos, dict) and len(loc) >= 2 and loc[0] in ('nodos', 'enlaces') and isinstance(loc[1], int):
        try:
            item = datos[loc[0]][loc[1]]
            nombre = item.get('nombre') or item.get('id')
            return ' '.join(str(x) for x in [nombre] + loc[2:])
        except (KeyError, IndexError, TypeError, AttributeError):
            pass
    return '.'.join(str(x) for x in loc)


class PedidoPing(BaseModel):
    destino: IPv4Address
    cantidad: int = Field(default=1, ge=1, le=5)


class PedidoPdu(PduSimple):
    """Un PDU a disparar: los mismos campos (y validaciones) que el del escenario; el id no hace falta."""
    id: str = Field(default='pdu', pattern=ID_RE)


class PedidoEnergia(BaseModel):
    encendido: bool


class PedidoIpconfig(BaseModel):
    """Escritorio → Configuración IP: estática o DHCP, aplicada en vivo."""
    modo: Literal['estatica', 'dhcp']
    ip: Optional[IPv4Interface] = None
    gateway: Optional[IPv4Address] = None
    dns: Optional[IPv4Address] = None

    @field_validator('ip', mode='before')
    @classmethod
    def _con_prefijo(cls, v):
        if isinstance(v, str) and v and '/' not in v:
            raise ValueError(t('falta el prefijo de red, por ejemplo 10.0.0.1/24'))
        return v or None

    @model_validator(mode='after')
    def _coherente(self):
        if self.modo == 'estatica':
            if self.ip is None:
                raise ValueError(t('con IP estática hace falta la dirección IP'))
            red = self.ip.network
            if red.prefixlen < 31 and self.ip.ip in (red.network_address, red.broadcast_address):
                raise ValueError(t('%s es la dirección de red o de broadcast de %s') % (self.ip.ip, red))
            if self.gateway is not None and self.gateway not in red:
                raise ValueError(t('el gateway %s no está en la red %s') % (self.gateway, red))
            if self.gateway == self.ip.ip:
                raise ValueError(t('el gateway no puede ser la propia IP'))
        return self


# http://host[:puerto][/ruta]: solo HTTP, sin usuario ni contraseña; host con letras, números, '.' y '-'.
URL_RE = r"^http://[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?(/[A-Za-z0-9._~%!$&'()*+,;=:@/?-]*)?$"


class PedidoNavegar(BaseModel):
    url: str = Field(pattern=URL_RE, max_length=2000)


class PedidoEnlace(BaseModel):
    arriba: bool


def ID():
    # Un Path nuevo por parámetro: FastAPI fija el alias en el objeto, y uno compartido hacía que
    # /api/enlaces/{enlace_id}/estado pidiera "nodo_id" y respondiera siempre 422.
    return Path(pattern=ID_RE)


def crear_app(controlador, config):
    async def vencer():
        """Al vencer la sesión se detiene la red; se puede llamar varias veces."""
        if controlador.estado in (ACTIVA, INICIANDO):
            try:
                await controlador.detener()   # espera a un inicio en curso (mismo candado)
            except Conflicto:
                pass                          # ya la detuvo otro pedido, o el inicio falló
            except Exception:
                pass                          # el error queda en el estado de la red

    async def vigilar_vencimiento():
        while True:
            falta = config.vence - config.reloj()
            if falta <= 0:
                await vencer()
                return
            await asyncio.sleep(min(falta, REVISION_VENCIMIENTO))

    @contextlib.asynccontextmanager
    async def vida(app):
        controlador.conectar_bus(asyncio.get_running_loop())
        vigia = asyncio.create_task(vigilar_vencimiento()) if config.vence is not None else None
        yield
        if vigia is not None:
            vigia.cancel()
        await controlador.apagar()

    app = FastAPI(title='minired', debug=False, lifespan=vida, docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.state.controlador = controlador
    app.state.config = config
    app.state.vencer = vencer

    # Se registra antes que MiddlewareSeguridad para quedar por dentro: sin token no se llega
    # acá y un pedido anónimo no se entera de si la sesión venció.
    @app.middleware('http')
    async def vencimiento(request: Request, call_next):
        if config.vencida() and request.url.path.startswith('/api/'):
            await vencer()
            if request.method not in METODOS_LECTURA:
                return JSONResponse({'detalle': t('la sesión de laboratorio terminó: la red se detuvo')},
                                    status_code=410)
        return await call_next(request)

    app.add_middleware(MiddlewareSeguridad, config=config)

    @app.middleware('http')
    async def cabeceras(request: Request, call_next):
        fijar(request.headers.get('x-idioma'))  # es, en o pt; lo demás se ignora
        if _largo_declarado(request) > MAX_CUERPO:
            # Antes de leer nada: un cuerpo gigante no llega a memoria.
            resp = JSONResponse({'detalle': t('el pedido es demasiado grande')}, status_code=413)
        else:
            resp = await call_next(request)
        for k, v in CABECERAS_SEGURIDAD.items():
            resp.headers.setdefault(k, v)
        resp.headers.setdefault('Content-Security-Policy', politica_contenido(config))
        return resp

    @app.exception_handler(Conflicto)
    async def _conflicto(request, exc):
        return JSONResponse({'detalle': str(exc)}, status_code=409)

    # --- laboratorio y red -------------------------------------------------

    @app.get('/api/estado')
    async def estado():
        # vence y ahora (del reloj de esta máquina) le permiten a la interfaz contar el tiempo
        # restante aunque el reloj del navegador esté corrido.
        return {**controlador.estado_dict(), 'vence': config.vence, 'ahora': int(config.reloj())}

    @app.get('/api/lab')
    async def leer_lab():
        return controlador.lab.model_dump(mode='json')

    async def _leer_lab(request):
        # Sin Content-Length (chunked) el middleware no lo puede ver: se corta al leer.
        cuerpo = bytearray()
        async for trozo in request.stream():
            cuerpo += trozo
            if len(cuerpo) > MAX_CUERPO:
                raise HTTPException(413, t('el pedido es demasiado grande'))
        try:
            datos = json.loads(bytes(cuerpo))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise HTTPException(400, t('el cuerpo no es JSON')) from None
        except RecursionError:
            raise HTTPException(400, t('el JSON tiene demasiados niveles de anidamiento')) from None
        try:
            return Lab.model_validate(datos), []
        except ValidationError as exc:
            return None, errores_en_espanol(exc, datos)
        except RecursionError:
            raise HTTPException(400, t('el JSON tiene demasiados niveles de anidamiento')) from None

    @app.post('/api/lab/validar')
    async def validar(request: Request):
        lab, errores = await _leer_lab(request)
        return {'ok': lab is not None, 'errores': errores}

    @app.put('/api/lab')
    async def guardar(request: Request):
        lab, errores = await _leer_lab(request)
        if lab is None:
            return JSONResponse({'detalle': t('laboratorio inválido'), 'errores': errores}, status_code=422)
        await controlador.guardar_lab(lab)
        return {'ok': True}

    @app.post('/api/red/iniciar')
    async def iniciar():
        try:
            await controlador.iniciar()
        except Conflicto:
            raise
        except Exception as exc:
            return JSONResponse({'detalle': controlador.error or str(exc)}, status_code=500)
        return controlador.estado_dict()

    @app.post('/api/red/detener')
    async def detener():
        try:
            await controlador.detener()
        except Conflicto:
            raise
        except Exception as exc:
            return JSONResponse({'detalle': controlador.error or str(exc)}, status_code=500)
        return controlador.estado_dict()

    @app.post('/api/nodos/{nodo_id}/ping')
    async def ping(pedido: PedidoPing, nodo_id: str = ID()):
        if controlador.lab.nodo(nodo_id) is None:
            raise HTTPException(404, t('nodo inexistente'))
        return await controlador.ping(nodo_id, pedido.destino, pedido.cantidad)

    @app.post('/api/nodos/{nodo_id}/dhcp')
    async def dhcp(nodo_id: str = ID()):
        if controlador.lab.nodo(nodo_id) is None:
            raise HTTPException(404, t('nodo inexistente'))
        return await controlador.dhcp(nodo_id)

    @app.get('/api/nodos/{nodo_id}/diagnostico')
    async def diagnostico(nodo_id: str = ID()):
        if controlador.lab.nodo(nodo_id) is None:
            raise HTTPException(404, t('nodo inexistente'))
        return await controlador.diagnostico(nodo_id)

    # --- funciones estilo Packet Tracer ------------------------------------

    @app.post('/api/pdus/disparar')
    async def disparar_pdu(pedido: PedidoPdu):
        for nodo_id in (pedido.origen, pedido.destino):
            if controlador.lab.nodo(nodo_id) is None:
                raise HTTPException(404, t('equipo inexistente: %s') % nodo_id)
        return await controlador.disparar_pdu(pedido.origen, pedido.destino, pedido.protocolo, pedido.puerto,
                                              pedido.ttl, pedido.tamano, pedido.cantidad)

    @app.post('/api/nodos/{nodo_id}/energia')
    async def energia(pedido: PedidoEnergia, nodo_id: str = ID()):
        try:
            return await controlador.energia(nodo_id, pedido.encendido)
        except KeyError:
            raise HTTPException(404, t('nodo inexistente')) from None

    @app.get('/api/enlaces/estado')
    async def estado_enlaces():
        return await controlador.estado_enlaces()

    @app.get('/api/nodos/{nodo_id}/ipconfig')
    async def ver_ipconfig(nodo_id: str = ID()):
        if controlador.lab.nodo(nodo_id) is None:
            raise HTTPException(404, t('nodo inexistente'))
        return await controlador.ipconfig(nodo_id)

    @app.post('/api/nodos/{nodo_id}/ipconfig')
    async def aplicar_ipconfig(pedido: PedidoIpconfig, nodo_id: str = ID()):
        if controlador.lab.nodo(nodo_id) is None:
            raise HTTPException(404, t('nodo inexistente'))
        return await controlador.aplicar_ipconfig(nodo_id, pedido.modo, pedido.ip, pedido.gateway, pedido.dns)

    @app.post('/api/nodos/{nodo_id}/navegar')
    async def navegar(pedido: PedidoNavegar, nodo_id: str = ID()):
        if controlador.lab.nodo(nodo_id) is None:
            raise HTTPException(404, t('nodo inexistente'))
        return await controlador.navegar(nodo_id, pedido.url)

    @app.get('/api/nodos/{nodo_id}/tablas')
    async def tablas(nodo_id: str = ID()):
        if controlador.lab.nodo(nodo_id) is None:
            raise HTTPException(404, t('nodo inexistente'))
        return await controlador.tablas(nodo_id)

    @app.post('/api/enlaces/{enlace_id}/estado')
    async def estado_enlace(pedido: PedidoEnlace, enlace_id: str = ID()):
        try:
            await controlador.enlace(enlace_id, pedido.arriba)
        except KeyError:
            raise HTTPException(404, t('enlace inexistente')) from None
        return {'ok': True}

    # --- captura -----------------------------------------------------------

    @app.post('/api/captura/iniciar')
    async def captura_iniciar():
        try:
            await controlador.iniciar_captura()
        except Conflicto:
            raise
        except Exception as exc:
            return JSONResponse({'detalle': t('no se pudo iniciar la captura: %s') % exc}, status_code=500)
        return controlador.captura.estado()

    @app.post('/api/captura/detener')
    async def captura_detener():
        await controlador.detener_captura()
        return controlador.captura.estado()

    def _sesion():
        if controlador.captura is None:
            raise HTTPException(404, t('no hay captura'))
        return controlador.captura

    @app.get('/api/captura/observaciones')
    async def observaciones(desde: int = Query(0, ge=0)):
        sesion = _sesion()
        return {'items': sesion.lista(desde), **sesion.estado()}

    @app.get('/api/captura/observaciones/{obs_id}/capas')
    async def capas(obs_id: str = Path(pattern=r'^o[0-9]{1,9}$')):
        sesion = _sesion()
        try:
            datos = await asyncio.to_thread(sesion.capas, obs_id)
        except ErrorDisector as exc:
            raise HTTPException(500, str(exc)) from None
        if datos is None:
            raise HTTPException(404, t('observación inexistente'))
        return datos

    @app.get('/api/captura/observaciones/{obs_id}/osi')
    async def osi(obs_id: str = Path(pattern=r'^o[0-9]{1,9}$')):
        sesion = _sesion()
        datos = await asyncio.to_thread(sesion.osi, obs_id)
        if datos is None:
            raise HTTPException(404, t('observación inexistente'))
        return datos

    @app.get('/api/captura/pcap')
    async def pcap():
        sesion = _sesion()

        def armar():
            # Archivo temporal anónimo (sin nombre en disco): se libera al cerrarlo, aunque el
            # cliente corte la descarga o el proceso termine. Así la RAM no crece con la captura.
            f = tempfile.TemporaryFile(dir=sesion.directorio)
            try:
                sesion.escribir_pcapng(f)
                largo = f.tell()
                f.seek(0)
            except BaseException:
                f.close()
                raise
            return f, largo

        f, largo = await asyncio.to_thread(armar)

        def trozos():
            with f:
                while True:
                    datos = f.read(1 << 16)
                    if not datos:
                        return
                    yield datos

        return StreamingResponse(trozos(), media_type='application/octet-stream',
                                 headers={'Content-Disposition': 'attachment; filename="minired-captura.pcapng"',
                                          'Content-Length': str(largo)})

    # --- WebSocket ---------------------------------------------------------

    @app.websocket('/ws/eventos')
    async def ws_eventos(ws: WebSocket):
        fijar(ws.query_params.get('idioma'))
        await ws.accept(subprotocol=SUBPROTOCOLO)
        cola = controlador.bus.suscribir()

        async def hasta_desconectar():
            # Sin esto, un cliente que se va deja la tarea esperando la cola para siempre
            # (y uvicorn no termina al apagarse).
            while (await ws.receive())['type'] != 'websocket.disconnect':
                pass

        desconexion = asyncio.create_task(hasta_desconectar())
        try:
            await ws.send_json(controlador.estado_dict())
            if controlador.captura is not None:
                await ws.send_json({'tipo': 'observaciones', 'reinicio': True,
                                    'items': controlador.captura.lista(0),
                                    'descartadas_vista': controlador.captura.descartadas_vista})
            avisados = 0
            while True:
                siguiente = asyncio.create_task(cola.get())
                await asyncio.wait({siguiente, desconexion}, return_when=asyncio.FIRST_COMPLETED)
                if desconexion.done():
                    siguiente.cancel()
                    return
                msg = siguiente.result()
                if cola.perdidos != avisados:
                    avisados = cola.perdidos
                    await ws.send_json({'tipo': 'aviso', 'perdidos': avisados,
                                        'texto': t('la vista en vivo perdió eventos; se recarga la lista')})
                await ws.send_json(msg)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            desconexion.cancel()
            controlador.bus.desuscribir(cola)

    @app.websocket('/ws/terminal/{nodo_id}')
    async def ws_terminal(ws: WebSocket, nodo_id: str):
        fijar(ws.query_params.get('idioma'))
        nodo = controlador.lab.nodo(nodo_id)
        await ws.accept(subprotocol=SUBPROTOCOLO)
        if config.vencida():
            await vencer()
            await ws.close(4410, t('la sesión de laboratorio terminó'))
            return
        if nodo is None or nodo.tipo.value == 'switch':
            await ws.close(4404, t('solo PC y routers tienen terminal'))
            return
        try:
            terminal = await controlador.abrir_terminal(nodo_id)
        except Exception as exc:
            await ws.close(4409, str(exc)[:120])
            return
        await _puente_pty(ws, controlador, terminal)

    # --- interfaz compilada ------------------------------------------------

    if os.path.isdir(DIST):
        @app.get('/{ruta:path}', include_in_schema=False)
        async def estaticos(ruta: str):
            if ruta.split('/')[0] in ('api', 'ws'):
                raise HTTPException(404, t('ruta inexistente'))
            destino = os.path.realpath(os.path.join(DIST, ruta))
            if ruta and destino.startswith(os.path.realpath(DIST) + os.sep) and os.path.isfile(destino):
                return FileResponse(destino)
            return FileResponse(os.path.join(DIST, 'index.html'))

    return app


def _largo_declarado(request):
    try:
        return int(request.headers.get('content-length') or 0)
    except ValueError:
        return MAX_CUERPO + 1


async def _puente_pty(ws, controlador, terminal):
    """Une el WebSocket con el PTY sin bloquear nunca el event loop.

    Lectura y escritura del fd (no bloqueante) las atiende el loop con add_reader/add_writer.
    La entrada se encola y se escribe cuando el PTY la acepta; si un proceso no lee stdin
    (ping, sleep) la cola se llena y lo que llega después se descarta con un aviso. Se eligió
    descartar en lugar de dejar de leer el WS porque así el puente sigue atendiendo el resize
    y el cierre del navegador, y la memoria queda acotada sin depender del cliente.
    """
    loop = asyncio.get_running_loop()
    fd = terminal.maestro
    salida = asyncio.Queue()        # acotada a mano (MAX_SALIDA) para que el b'' final siempre entre
    MAX_SALIDA = 256
    entrada = bytearray()
    estado = {'leyendo': False, 'escribiendo': False, 'reanudar': False, 'avisado': False}

    def legible():
        if salida.qsize() >= MAX_SALIDA:
            quitar_lector()                           # contrapresión: se reanuda al vaciar
            estado['reanudar'] = True
            return
        try:
            datos = os.read(fd, 65536)
        except BlockingIOError:
            return
        except OSError:                               # EIO: bash terminó y se cerró el esclavo
            datos = b''
        if not datos:
            quitar_lector()
        salida.put_nowait(datos)

    def escribible():
        try:
            n = os.write(fd, entrada)
        except BlockingIOError:
            return
        except OSError:                               # bash terminó: lo pendiente ya no va
            entrada.clear()
            n = 0
        del entrada[:n]
        if not entrada:
            quitar_escritor()
            estado['avisado'] = False

    def poner_lector():
        if not estado['leyendo'] and not terminal.cerrada:
            loop.add_reader(fd, legible)
            estado['leyendo'] = True

    def quitar_lector():
        if estado['leyendo']:
            loop.remove_reader(fd)
            estado['leyendo'] = False

    def quitar_escritor():
        if estado['escribiendo']:
            loop.remove_writer(fd)
            estado['escribiendo'] = False

    def escribir(datos):
        if terminal.cerrada:
            return
        if len(entrada) + len(datos) > MAX_ENTRADA_PTY:
            if not estado['avisado']:
                estado['avisado'] = True
                aviso = '\r\n[minired: %s]\r\n' % t('la terminal no está leyendo lo que escribís: '
                                                      'se descartó la entrada')
                salida.put_nowait(aviso.encode())
            return
        entrada.extend(datos)
        if not estado['escribiendo']:
            escribible()                              # casi siempre entra de una
            if entrada and not terminal.cerrada:
                loop.add_writer(fd, escribible)
                estado['escribiendo'] = True

    def desconectar():
        """Terminal.cerrar() lo llama antes de cerrar el fd (también al detener la red)."""
        quitar_lector()
        quitar_escritor()
        entrada.clear()
        salida.put_nowait(b'')                        # hacia_navegador cierra el WS

    terminal.al_cerrar = desconectar
    if terminal.cerrada:                              # la red se detuvo mientras se abría
        await ws.close(1000, t('terminal cerrada'))
        return
    poner_lector()

    async def hacia_navegador():
        while True:
            datos = await salida.get()
            if estado['reanudar'] and salida.qsize() < MAX_SALIDA // 2:
                estado['reanudar'] = False
                poner_lector()
            if not datos:
                await ws.close(1000, t('terminal cerrada'))
                return
            await ws.send_bytes(datos)

    tarea = asyncio.create_task(hacia_navegador())
    try:
        while True:
            msg = await ws.receive()
            if msg['type'] == 'websocket.disconnect':
                break
            if msg.get('bytes') is not None:
                escribir(msg['bytes'])
            elif msg.get('text') is not None:
                try:
                    ctl = json.loads(msg['text'])
                    if ctl.get('tipo') == 'resize':
                        terminal.redimensionar(ctl['filas'], ctl['columnas'])
                except (ValueError, KeyError, TypeError):
                    pass
    except (WebSocketDisconnect, OSError, RuntimeError):
        pass
    finally:
        tarea.cancel()
        quitar_lector()
        quitar_escritor()
        await controlador.cerrar_terminal(terminal)
