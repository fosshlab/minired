"""Sesión de captura: un capturador por extremo de cada enlace, correlación en vivo y PCAPng."""

import heapq
import os
import shutil
import tempfile
import threading
import time

from . import disector
from ..i18n import t
from .capturador import Capturador, Cuota
from .correlador import Correlador, Observacion
from .decodificar import decodificar
from .pcap import escribir_pcapng, leer_registros


class ErrorCaptura(Exception):
    pass


class SesionCaptura:
    MAX_OBSERVACIONES = 5000
    INTERVALO_S = 0.1
    # Tope de lo que se guarda en disco entre todos los extremos (cada frame se guarda una vez por
    # interfaz que lo recibe). Alcanza para cualquier práctica; un ping -f o un iperf lo alcanzan.
    MAX_BYTES = 200 * 1024 * 1024

    def __init__(self, plan, popen, publicar, directorio_base=None, reloj=time.time_ns, en_espera=(),
                 instantanea=None):
        """popen(nodo_id, argv, **kw): proceso en el namespace del nodo.
        publicar(dict): envía un evento a la interfaz (debe ser seguro entre hilos).
        en_espera: enlaces caídos al empezar; tcpdump no abre una interfaz caída
        ("That device is not up"), así que sus extremos arrancan en activar_enlace().
        """
        self.en_espera = set(en_espera)
        # Estado de la red (rutas, ARP, tabla MAC) al iniciar y al detener: la vista OSI lo usa
        # para explicar decisiones. No es el instante exacto de cada paquete, y se dice.
        self._instantanea = instantanea
        self.estado_red = {}
        self.plan = plan
        self._popen = popen
        self._publicar = publicar
        self._reloj = reloj
        self.directorio = tempfile.mkdtemp(prefix='minired-captura-', dir=directorio_base)  # 0700
        self.correlador = Correlador({n.id: n.tipo for n in plan.lab.nodos})
        self.observaciones = []
        self.por_id = {}
        self._por_registro = {}       # (archivo, n) -> Observacion
        self.descartadas_vista = 0
        self.t0_ns = None
        self.activa = False
        self._seq = 0
        self._lock = threading.Lock()
        # Ciclo de vida (activar_enlace y detener): distinto de _lock, que los hilos lectores toman
        # en _al_recibir mientras detener() los espera.
        self._ciclo = threading.Lock()
        self._fin = threading.Event()
        self._ticker = None
        self._capas = {}
        extremos = sorted(plan.por_intf.values(), key=lambda e: (e.enlace, e.extremo))
        self.cuota = Cuota(self.MAX_BYTES)
        self.capturadores = [Capturador(ep, os.path.join(self.directorio, ep.intf + '.pcap'),
                                        self._al_recibir, self.cuota) for ep in extremos]

    # --- ciclo de vida -----------------------------------------------------

    def iniciar(self, timeout=5.0):
        self.t0_ns = self._reloj()
        self._tomar_estado('inicio')
        try:
            activos = [c for c in self.capturadores if c.extremo.enlace not in self.en_espera]
            self._arrancar(activos, timeout)
        except Exception:
            for cap in self.capturadores:
                cap.detener()
            raise
        self.activa = True
        self._ticker = threading.Thread(target=self._bucle, name='captura-correlador', daemon=True)
        self._ticker.start()

    def activar_enlace(self, enlace_id, timeout=5.0):
        """Arranca los capturadores que esperaban a que este enlace se suba."""
        # Con el candado: si detener() ya recorrió los capturadores, uno arrancado ahora quedaría
        # huérfano escribiendo en un directorio que descartar() borra.
        with self._ciclo:
            if not self.activa or enlace_id not in self.en_espera:
                return
            self.en_espera.discard(enlace_id)
            self._arrancar([c for c in self.capturadores
                            if c.extremo.enlace == enlace_id and c.proceso is None], timeout)

    def _arrancar(self, capturadores, timeout):
        for cap in capturadores:
            cap.iniciar(lambda argv, _ep=cap.extremo, **kw: self._popen(_ep.nodo, argv, **kw))
        limite = time.monotonic() + timeout
        for cap in capturadores:
            cap.esperar_listo(max(0.0, limite - time.monotonic()))
            if cap.proceso.poll() is not None:
                raise ErrorCaptura(t('tcpdump en %s terminó: %s') % (cap.extremo.intf, cap.mensaje_error()))
            if not cap._listo.is_set():
                raise ErrorCaptura(t('tcpdump en %s no empezó a capturar a tiempo') % cap.extremo.intf)

    def detener(self):
        with self._ciclo:
            if not self.activa:
                return
            for cap in self.capturadores:
                cap.detener()
            self._fin.set()
            self._ticker.join()
            with self._lock:
                self._guardar(self.correlador.confirmar_todo())
            self._tomar_estado('fin')
            self.activa = False
        self._publicar({'tipo': 'captura', **self.estado()})

    def descartar(self):
        self.detener()
        shutil.rmtree(self.directorio, ignore_errors=True)

    def _tomar_estado(self, momento):
        if self._instantanea is None:
            return
        try:
            self.estado_red[momento] = self._instantanea()
        except Exception as exc:          # sin estado se explica menos, pero la captura sigue
            self.estado_red[momento] = {'error': str(exc)}

    # --- datos en vivo -----------------------------------------------------

    def _al_recibir(self, ep, reg):
        opuesto = self.plan.extremo_opuesto(ep.enlace, ep.extremo)
        resumen = decodificar(reg.datos)
        with self._lock:
            self._seq += 1
            obs = Observacion(self._seq, reg.ts_ns, ep.enlace, ep.extremo, ep.nodo, opuesto.nodo,
                              ep.intf, reg.datos, reg.largo_original, ep.intf + '.pcap', reg.n, resumen)
            self.correlador.agregar(obs)

    def _bucle(self):
        while not self._fin.wait(self.INTERVALO_S):
            with self._lock:
                self._guardar(self.correlador.confirmar(self._reloj()))

    def _guardar(self, confirmadas):
        nuevas = []
        for obs in confirmadas:
            if len(self.observaciones) >= self.MAX_OBSERVACIONES:
                self.descartadas_vista += 1
                continue
            self.observaciones.append(obs)
            self.por_id[obs.id] = obs
            self._por_registro[(obs.pcap_archivo, obs.pcap_n)] = obs
            nuevas.append(obs.a_dict(self.t0_ns))
        if nuevas or confirmadas:
            self._publicar({'tipo': 'observaciones', 'items': nuevas,
                            'descartadas_vista': self.descartadas_vista})

    # --- consultas ---------------------------------------------------------

    def lista(self, desde=0):
        """Observaciones confirmadas en orden de tiempo, a partir de la posición `desde`."""
        with self._lock:
            return [o.a_dict(self.t0_ns) for o in self.observaciones[desde:]]

    def estado(self):
        return {
            'activa': self.activa,
            'observaciones': len(self.observaciones),
            'descartadas_vista': self.descartadas_vista,
            # Se llegó al tope de disco: lo capturado después no se guardó ni se muestra.
            'limite_alcanzado': self.cuota.alcanzada,
            'limite_bytes': self.cuota.maximo,
            'bytes_guardados': self.cuota.usados,
            'capturadores': [c.estadisticas() for c in self.capturadores],
        }

    def capas(self, obs_id):
        obs = self.por_id.get(obs_id)
        if obs is None:
            return None
        if obs_id not in self._capas:
            self._capas[obs_id] = disector.disecar(obs.ts_ns, obs.largo, obs.datos)
        return {'id': obs.id, 'intf': obs.intf, 'pcap': {'archivo': obs.pcap_archivo, 'n': obs.pcap_n},
                'hex': obs.datos.hex(), 'capas': self._capas[obs_id]}

    def osi(self, obs_id):
        """Vista OSI (capas de entrada y salida y decisiones) de una observación confirmada."""
        from .interpretar import Interprete
        with self._lock:
            if obs_id not in self.por_id:
                return None
            observaciones = list(self.observaciones)
        visita = Interprete(self.plan, observaciones, self.estado_red).visita(obs_id)
        visita['estado_red'] = sorted(k for k, v in self.estado_red.items() if 'error' not in v)
        return visita

    def escribir_pcapng(self, f):
        """Une los PCAP de todos los extremos en un PCAPng ordenado por tiempo.

        Cada frame queda en la interfaz donde se capturó, marcado como entrada,
        con el comentario "<observación> <paquete lógico>" que usa la interfaz web.
        Se lee y se escribe de a un registro (mezcla ordenada de los archivos): la memoria
        no crece con el tamaño de la captura.
        """
        interfaces = []
        fuentes = []
        for idx, cap in enumerate(self.capturadores):
            ep = cap.extremo
            opuesto = self.plan.extremo_opuesto(ep.enlace, ep.extremo)
            interfaces.append((ep.intf, 'enlace %s: llega a %s desde %s'
                               % (ep.enlace, ep.nombre_nodo, opuesto.nombre_nodo)))
            if os.path.exists(cap.ruta):
                fuentes.append(self._paquetes_de(idx, cap.ruta))
        cuenta = [0]

        def contados(paquetes):
            for p in paquetes:
                cuenta[0] += 1
                yield p
        # heapq.merge es estable: a igual tiempo respeta el orden de los extremos y del archivo,
        # igual que el sort de antes.
        escribir_pcapng(f, interfaces, contados(heapq.merge(*fuentes, key=lambda p: p[1])))
        return cuenta[0]

    def _paquetes_de(self, idx, ruta):
        archivo = os.path.basename(ruta)
        for reg in leer_registros(ruta):
            obs = self._por_registro.get((archivo, reg.n))
            comentario = None
            if obs is not None:
                comentario = 'minired %s %s %s' % (obs.id, obs.paquete, obs.confianza)
            yield (idx, reg.ts_ns, reg.largo_original, reg.datos, comentario)
