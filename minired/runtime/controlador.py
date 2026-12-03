"""Estado de la aplicación: laboratorio en diseño, red en marcha, captura y terminales.

Las operaciones que tocan Mininet se ejecutan en el Worker. Las de ciclo de
vida se serializan con un candado asyncio para que dos clics no se crucen.
"""

import asyncio
import fcntl
import os
import pty
import struct
import termios

from ..captura.sesion_captura import SesionCaptura
from ..i18n import t
from ..modelo.a_mininet import planificar
from ..modelo.topologia import Lab
from .procesos import matar_sesion
from .worker import Worker

DISENO = 'diseño'
INICIANDO = 'iniciando'
ACTIVA = 'activa'
DETENIENDO = 'deteniendo'
ERROR = 'error'


class Conflicto(Exception):
    """Operación no permitida en el estado actual (HTTP 409)."""


class Bus:
    """Difunde eventos a los WebSocket conectados. publicar() se puede llamar desde cualquier hilo."""

    MAX_COLA = 2000

    def __init__(self, loop):
        self.loop = loop
        self.colas = set()

    def suscribir(self):
        cola = asyncio.Queue(self.MAX_COLA)
        cola.perdidos = 0
        self.colas.add(cola)
        return cola

    def desuscribir(self, cola):
        self.colas.discard(cola)

    def publicar(self, msg):
        try:
            self.loop.call_soon_threadsafe(self._difundir, msg)
        except RuntimeError:      # loop cerrado al apagar
            pass

    def _difundir(self, msg):
        for cola in list(self.colas):
            try:
                cola.put_nowait(msg)
            except asyncio.QueueFull:
                cola.perdidos += 1     # el WS lo avisa; la lista completa sigue en /api/captura


class Terminal:
    """Sesión de bash en un PTY. El fd maestro es no bloqueante: el puente WebSocket lo atiende
    desde el event loop, y un write bloqueante congelaría el servidor entero (S1)."""

    def __init__(self, proceso, maestro):
        self.proceso = proceso
        self.maestro = maestro
        self.cerrada = False
        # El puente fija esta función: saca el fd del loop y cierra el WS. Se llama ANTES de
        # cerrar el fd, porque el número se puede reutilizar enseguida para otro archivo.
        self.al_cerrar = None
        os.set_blocking(maestro, False)

    def redimensionar(self, filas, columnas):
        if self.cerrada:
            return
        filas = max(1, min(int(filas), 500))
        columnas = max(1, min(int(columnas), 1000))
        fcntl.ioctl(self.maestro, termios.TIOCSWINSZ, struct.pack('HHHH', filas, columnas, 0, 0))

    async def cerrar(self):
        """Se llama desde el event loop. Lo que bloquea (recorrer /proc, esperar al proceso)
        va a un hilo."""
        if self.cerrada:
            return
        self.cerrada = True
        if self.al_cerrar is not None:
            self.al_cerrar()
        try:
            os.close(self.maestro)
        except OSError:
            pass
        await asyncio.to_thread(self._terminar)

    def _terminar(self):
        matar_sesion(self.proceso.pid)
        try:
            self.proceso.wait(5)
        except Exception:
            pass


class Controlador:
    def __init__(self, fabrica_red, directorio_capturas=None, fabrica_captura=SesionCaptura):
        self.fabrica_red = fabrica_red
        self.fabrica_captura = fabrica_captura
        self.directorio_capturas = directorio_capturas
        self.worker = Worker()
        self.lab = Lab()
        self.estado = DISENO
        self.error = None
        self.plan = None
        self.red = None
        self.captura = None
        self.terminales = set()
        self.enlaces_caidos = set()   # enlaces bajados a mano con la red activa
        self.apagados = set()         # equipos apagados con la red activa
        self.bus = None
        self._candado = asyncio.Lock()

    def conectar_bus(self, loop):
        self.bus = Bus(loop)

    def publicar(self, msg):
        if self.bus is not None:
            self.bus.publicar(msg)

    def estado_dict(self):
        return {
            'tipo': 'estado',
            'estado': self.estado,
            'error': self.error,
            'enlaces': self.plan.mapa_publico() if self.plan else None,
            'enlaces_caidos': sorted(self.enlaces_caidos),
            'apagados': sorted(self.apagados),
            'captura': self.captura.estado() if self.captura else None,
        }

    def _cambiar(self, estado, error=None):
        self.estado = estado
        self.error = error
        self.publicar(self.estado_dict())

    # --- laboratorio y red -------------------------------------------------

    async def guardar_lab(self, lab):
        async with self._candado:
            if self.estado not in (DISENO, ERROR):
                raise Conflicto(t('detené la red antes de cambiar la topología'))
            self.lab = lab
            if self.estado == ERROR:
                self._cambiar(DISENO)

    async def iniciar(self):
        async with self._candado:
            if self.estado not in (DISENO, ERROR):
                raise Conflicto(t('la red ya está %s') % self.estado)
            if not self.lab.nodos:
                raise Conflicto(t('el laboratorio está vacío'))
            plan = planificar(self.lab)
            red = self.fabrica_red(plan)
            self._cambiar(INICIANDO)
            try:
                await self.worker.run(red.iniciar)
            except Exception as exc:
                self._cambiar(ERROR, t('no se pudo iniciar la red: %s') % exc)
                raise
            self.plan, self.red = plan, red
            self.enlaces_caidos = {e.id for e in self.lab.enlaces if e.desconectado}
            self.apagados = set()
            self._cambiar(ACTIVA)

    async def detener(self):
        async with self._candado:
            if self.estado != ACTIVA:
                raise Conflicto(t('la red no está activa'))
            self._cambiar(DETENIENDO)
            try:
                await asyncio.gather(*(terminal.cerrar() for terminal in list(self.terminales)))
                self.terminales.clear()
                await self._detener_captura()
                await self.worker.run(self.red.detener)
            except Exception as exc:
                self._cambiar(ERROR, t('error al detener la red: %s') % exc)
                raise
            finally:
                if self.captura is not None:
                    await asyncio.to_thread(self.captura.descartar)
                    self.captura = None
                self.red = None
                self.plan = None
                self.enlaces_caidos = set()
                self.apagados = set()
            self._cambiar(DISENO)

    async def apagar(self):
        if self.estado == ACTIVA:
            try:
                await self.detener()
            except Exception:
                pass
        self.worker.cerrar(5)

    def _exigir_activa(self):
        if self.estado != ACTIVA:
            raise Conflicto(t('primero iniciá la red'))

    def _exigir_misma_red(self, red):
        """Después de un await, la red pudo detenerse (y self.red pasar a None): se verifica antes
        de encolar más trabajo, para responder 409 y no un 500 por AttributeError."""
        if self.red is not red or self.estado != ACTIVA:
            raise Conflicto(t('la red se detuvo mientras se atendía el pedido'))

    # --- acciones ----------------------------------------------------------

    async def ping(self, nodo_id, destino, cantidad):
        self._exigir_activa()
        nodo = self.lab.nodo(nodo_id)
        if nodo is None or nodo.tipo.value == 'switch':
            raise Conflicto(t('solo PC y routers hacen ping'))
        red = self.red    # se toma al encolar: el trabajo corre después, en el Worker
        return await self.worker.run(lambda: red.ping(nodo_id, destino, cantidad))

    # --- funciones estilo Packet Tracer ---------------------------------------

    def _exigir_host(self, nodo_id, que):
        nodo = self.lab.nodo(nodo_id)
        if nodo is None or nodo.tipo.value not in ('pc', 'servidor'):
            raise Conflicto(t('%s es solo para PC y servidores') % que)
        self._exigir_encendido(nodo_id)

    def _exigir_encendido(self, nodo_id):
        if nodo_id in self.apagados:
            raise Conflicto(t('%s está apagado: encendelo primero') % self.lab.nodo(nodo_id).nombre)

    async def disparar_pdu(self, origen, destino, protocolo='icmp', puerto=None, ttl=None, tamano=None,
                           cantidad=1):
        """PDU simple (un ping) o complejo (ICMP con TTL/tamaño, TCP o UDP a un puerto), resolviendo
        la IP del destino (también la de DHCP). El tráfico es real: con la simulación activa se ve."""
        self._exigir_activa()
        for nodo_id in (origen, destino):
            if self.lab.nodo(nodo_id).tipo.value == 'switch':
                raise Conflicto(t('un switch no tiene IP: elegí una PC, un servidor o un router'))
        if origen in self.apagados:
            # Como en PT: un equipo apagado no puede mandar nada. El destino apagado sí se prueba
            # (el PDU sale y falla, que es lo que hay que ver).
            return {'codigo': 1, 'ip': None, 'exito': False, 'resultado': 'origen_apagado',
                    'detalle': t('%s está apagado: no puede enviar el PDU.') % self.lab.nodo(origen).nombre,
                    'salida': ''}
        red = self.red
        ip = await asyncio.to_thread(red.ip_de, destino)
        if ip is None:
            raise Conflicto(t('%s todavía no tiene IP') % self.lab.nodo(destino).nombre)
        self._exigir_misma_red(red)
        r = await self.worker.run(lambda: red.pdu(origen, ip, protocolo, puerto, ttl, tamano, cantidad))
        return {**r, 'ip': ip, 'exito': r['codigo'] == 0}

    async def energia(self, nodo_id, encendido):
        """Apagar o encender un equipo con la red activa (no cambia el diseño guardado)."""
        self._exigir_activa()
        if self.lab.nodo(nodo_id) is None:
            raise KeyError(nodo_id)
        if encendido == (nodo_id not in self.apagados):
            return self.estado_dict()
        caidos = set(self.enlaces_caidos)
        red, captura = self.red, self.captura
        enlaces = await self.worker.run(lambda: red.energia(nodo_id, encendido, caidos))
        self._exigir_misma_red(red)
        if encendido:
            self.apagados.discard(nodo_id)
            if captura is not None and captura.activa:
                for eid in enlaces:
                    # activar_enlace vuelve a mirar si la captura sigue activa, con candado
                    await asyncio.to_thread(captura.activar_enlace, eid)
        else:
            self.apagados.add(nodo_id)   # tcpdump sigue vivo con la interfaz abajo: no hay que tocar la captura
        self.publicar(self.estado_dict())
        return self.estado_dict()

    async def estado_enlaces(self):
        """Luces de los puertos. Lectura sola: no pasa por la cola del worker (se consulta seguido)."""
        if self.estado != ACTIVA:
            return {}
        return await asyncio.to_thread(self.red.estado_enlaces)

    async def ipconfig(self, nodo_id):
        self._exigir_activa()
        self._exigir_host(nodo_id, t('la configuración IP'))
        r = await asyncio.to_thread(self.red.ipconfig, nodo_id)
        return {**r, 'dhcp_en_diseno': bool(self.lab.nodo(nodo_id).dhcp)}

    async def aplicar_ipconfig(self, nodo_id, modo, ip, gateway, dns):
        self._exigir_activa()
        self._exigir_host(nodo_id, t('la configuración IP'))
        red = self.red
        return await self.worker.run(lambda: red.aplicar_ipconfig(nodo_id, modo, ip, gateway, dns))

    async def navegar(self, nodo_id, url):
        self._exigir_activa()
        self._exigir_host(nodo_id, t('el navegador web'))
        return await asyncio.to_thread(self.red.navegar, nodo_id, url)

    async def tablas(self, nodo_id):
        self._exigir_activa()
        return await asyncio.to_thread(self.red.tablas, nodo_id)

    async def dhcp(self, nodo_id):
        self._exigir_activa()
        nodo = self.lab.nodo(nodo_id)
        if nodo is None or not nodo.dhcp:
            raise Conflicto(t('esa PC no está configurada para pedir IP por DHCP'))
        red = self.red
        return await self.worker.run(lambda: red.dhcp(nodo_id))

    async def diagnostico(self, nodo_id):
        self._exigir_activa()
        red = self.red
        return await self.worker.run(lambda: red.diagnostico(nodo_id))

    async def enlace(self, enlace_id, arriba):
        self._exigir_activa()
        if enlace_id not in self.plan.enlaces:
            raise KeyError(enlace_id)
        apagados = set(self.apagados)
        red, captura = self.red, self.captura
        await self.worker.run(lambda: red.enlace(enlace_id, arriba, apagados))
        self._exigir_misma_red(red)
        if arriba:
            self.enlaces_caidos.discard(enlace_id)
            if captura is not None and captura.activa:
                # tcpdump no abre una interfaz caída: esos extremos esperaban a que se suba.
                await asyncio.to_thread(captura.activar_enlace, enlace_id)
        else:
            self.enlaces_caidos.add(enlace_id)
        self.publicar(self.estado_dict())
        return self.estado_dict()

    # --- captura (modo simulación) -----------------------------------------

    async def iniciar_captura(self):
        async with self._candado:
            self._exigir_activa()
            if self.captura is not None and self.captura.activa:
                raise Conflicto(t('la captura ya está en marcha'))
            if self.captura is not None:
                await asyncio.to_thread(self.captura.descartar)
                self.captura = None
            red = self.red
            sesion = self.fabrica_captura(self.plan, lambda nodo, argv, **kw: red.popen(nodo, argv, **kw),
                                          self.publicar, self.directorio_capturas,
                                          en_espera=set(self.enlaces_caidos),
                                          instantanea=getattr(red, 'instantanea', None))
            try:
                await self.worker.run(sesion.iniciar)
            except Exception:
                await asyncio.to_thread(sesion.descartar)
                raise
            self.captura = sesion
            self.publicar({'tipo': 'captura', 'reinicio': True, **sesion.estado()})
            self.publicar(self.estado_dict())

    async def detener_captura(self):
        async with self._candado:
            if self.captura is None or not self.captura.activa:
                raise Conflicto(t('no hay una captura en marcha'))
            await self._detener_captura()
            self.publicar(self.estado_dict())

    async def _detener_captura(self):
        if self.captura is not None and self.captura.activa:
            await asyncio.to_thread(self.captura.detener)

    # --- terminales --------------------------------------------------------

    async def abrir_terminal(self, nodo_id):
        self._exigir_activa()
        self._exigir_encendido(nodo_id)
        red = self.red

        def crear():
            maestro, esclavo = pty.openpty()
            try:
                proceso = red.popen_terminal(nodo_id, esclavo)
            except Exception:
                os.close(maestro)
                raise
            finally:
                os.close(esclavo)
            return Terminal(proceso, maestro)

        terminal = await self.worker.run(crear)
        if self.red is not red or self.estado != ACTIVA:
            # detener() ya cerró las terminales: esta quedaría abierta sin red
            await terminal.cerrar()
            raise Conflicto(t('la red se detuvo mientras se atendía el pedido'))
        self.terminales.add(terminal)
        return terminal

    async def cerrar_terminal(self, terminal):
        self.terminales.discard(terminal)
        await terminal.cerrar()
