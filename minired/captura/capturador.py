"""Un tcpdump por extremo de enlace, capturando solo lo que LLEGA a esa interfaz (-Q in).

tcpdump escribe el PCAP por stdout; un hilo lo guarda tal cual en el archivo
del extremo (el original, para auditar) y a la vez lo decodifica en vivo.
"""

import os
import re
import shutil
import subprocess
import threading

from .pcap import LectorIncremental

RE_CAIDOS = re.compile(rb'(\d+) packets? dropped by kernel')
RE_CAPTURADOS = re.compile(rb'(\d+) packets? captured')


def argv_tcpdump(intf, tcpdump=None):
    return [tcpdump or shutil.which('tcpdump') or 'tcpdump', '-i', intf, '-Q', 'in', '-U', '-n',
            '-s', '0', '--immediate-mode', '--time-stamp-precision=nano', '-w', '-']


class Cuota:
    """Bytes que puede guardar en disco una sesión de captura; la comparten todos sus extremos.

    Sin tope, un ping -f o un iperf llena el disco en minutos (cada frame se guarda en los dos
    extremos de cada enlace que cruza). Al llegar al tope se deja de guardar en todos los extremos
    a la vez, para que el corte sea parejo.
    """

    def __init__(self, maximo=None):
        self.maximo = maximo
        self.usados = 0
        self.alcanzada = False
        self._lock = threading.Lock()

    def reservar(self, n):
        with self._lock:
            if self.alcanzada:
                return False
            if self.maximo is not None and self.usados + n > self.maximo:
                self.alcanzada = True
                return False
            self.usados += n
            return True


class Capturador:
    def __init__(self, extremo, ruta, al_recibir, cuota=None):
        """extremo: ExtremoPlan; ruta: archivo .pcap; al_recibir(extremo, registro) por cada frame.
        cuota: Cuota compartida de la sesión (sin ella no hay tope)."""
        self.extremo = extremo
        self.ruta = ruta
        self.al_recibir = al_recibir
        self.cuota = cuota if cuota is not None else Cuota()
        self.limite_alcanzado = False
        self.proceso = None
        self.error = None
        self.caidos_kernel = None
        self.capturados = None
        self._stderr = b''
        self._listo = threading.Event()
        self._hilos = []

    def iniciar(self, popen):
        """popen(argv, **kw) lanza el proceso en el namespace correcto."""
        self.proceso = popen(argv_tcpdump(self.extremo.intf), stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, bufsize=0)
        for destino in (self._leer_stdout, self._leer_stderr):
            hilo = threading.Thread(target=destino, daemon=True,
                                    name='captura-%s' % self.extremo.intf)
            hilo.start()
            self._hilos.append(hilo)

    def esperar_listo(self, timeout):
        return self._listo.wait(timeout)

    def _leer_stderr(self):
        for linea in iter(self.proceso.stderr.readline, b''):
            self._stderr += linea
            if b'listening on' in linea:
                self._listo.set()
        self._listo.set()

    def _leer_stdout(self):
        """Guarda en el archivo solo cabecera y registros completos (cada uno entra entero o no
        entra), así el archivo sigue siendo un PCAP válido cuando se corta por el tope y los
        números de registro coinciden con los que ve la interfaz."""
        lector = LectorIncremental()
        fd = self.proceso.stdout.fileno()
        pendiente = bytearray()       # leído pero todavía no guardado (un registro a medias)
        guardados = 0                 # bytes del flujo ya guardados
        decodificando = True
        with open(self.ruta, 'wb') as archivo:
            while True:
                trozo = os.read(fd, 65536)
                if not trozo:
                    break
                if self.limite_alcanzado:
                    continue              # se sigue leyendo para que tcpdump no se trabe
                if not decodificando:     # flujo corrupto: se guarda tal cual, hasta el tope
                    self._guardar(archivo, trozo)
                    continue
                pendiente += trozo
                try:
                    registros = lector.alimentar(trozo)
                    completos = lector.consumidos - guardados
                    if not self._guardar(archivo, pendiente[:completos]):
                        continue
                    del pendiente[:completos]
                    guardados += completos
                    for reg in registros:
                        self.al_recibir(self.extremo, reg)
                except Exception as exc:  # flujo corrupto: se deja de decodificar, el archivo sigue
                    self.error = str(exc)
                    decodificando = False
                    self._guardar(archivo, pendiente)
                    pendiente.clear()

    def _guardar(self, archivo, datos):
        if not datos:
            return True
        if not self.cuota.reservar(len(datos)):
            self.limite_alcanzado = True
            return False
        archivo.write(datos)
        archivo.flush()
        return True

    def detener(self, timeout=5):
        if self.proceso is None:
            return
        if self.proceso.poll() is None:
            self.proceso.terminate()
        try:
            self.proceso.wait(timeout)
        except subprocess.TimeoutExpired:
            self.proceso.kill()
            self.proceso.wait()
        for hilo in self._hilos:
            hilo.join(timeout)
        m = RE_CAIDOS.search(self._stderr)
        self.caidos_kernel = int(m.group(1)) if m else None
        m = RE_CAPTURADOS.search(self._stderr)
        self.capturados = int(m.group(1)) if m else None

    def estadisticas(self):
        return {'intf': self.extremo.intf, 'enlace': self.extremo.enlace,
                'capturados': self.capturados, 'caidos_kernel': self.caidos_kernel,
                'error': self.error, 'en_espera': self.proceso is None,
                'limite_alcanzado': self.limite_alcanzado}

    def mensaje_error(self):
        return self._stderr.decode(errors='replace').strip()
