import os


from minired.captura.correlador import Observacion
from minired.captura.decodificar import decodificar
from minired.captura.pcap import leer_archivo
from minired.modelo.a_mininet import planificar
from minired.modelo.topologia import Lab

DATOS = os.path.join(os.path.dirname(__file__), 'datos')


def lab_3pc(nombres=('xa1', 'xa2', 'xa3'), switch='xs1'):
    """3 PC + 1 switch, igual a la captura grabada en la VM (tests/datos/lan_3pc_ping)."""
    nodos = [{'id': 'sw', 'tipo': 'switch', 'nombre': switch, 'x': 0, 'y': 0}]
    enlaces = []
    for i, nombre in enumerate(nombres, start=1):
        nodos.append({'id': 'pc%d' % i, 'tipo': 'pc', 'nombre': nombre, 'x': 100 * i, 'y': 100,
                      'interfaces': [{'puerto': 0, 'ip': '10.0.0.%d/24' % i}]})
        enlaces.append({'id': 'e%d' % i, 'a': {'nodo': 'pc%d' % i, 'puerto': 0},
                        'b': {'nodo': 'sw', 'puerto': i}})
    return Lab.model_validate({'version': 1, 'nodos': nodos, 'enlaces': enlaces})


def observaciones_de(directorio, plan):
    """Lee un pcap por interfaz (nombre <intf>.pcap) y arma observaciones como lo hace la sesión."""
    obs = []
    seq = 0
    for intf, ep in sorted(plan.por_intf.items()):
        ruta = os.path.join(directorio, intf + '.pcap')
        if not os.path.exists(ruta):
            continue
        opuesto = plan.extremo_opuesto(ep.enlace, ep.extremo)
        for reg in leer_archivo(ruta):
            seq += 1
            obs.append(Observacion(seq, reg.ts_ns, ep.enlace, ep.extremo, ep.nodo, opuesto.nodo,
                                   intf, reg.datos, reg.largo_original, intf + '.pcap', reg.n,
                                   decodificar(reg.datos)))
    return obs




# --- dobles de prueba para el servidor (sin root) ---------------------------

import subprocess  # noqa: E402
import sys  # noqa: E402

TCPDUMP_FALSO = r'''
import os, struct, sys, time, signal
signal.signal(signal.SIGTERM, lambda *a: (sys.stderr.write("%d packets captured\n0 packets dropped by kernel\n" % n), sys.exit(0)))
n = 0
sys.stderr.write("tcpdump: listening on %s\n" % sys.argv[2]); sys.stderr.flush()
time.sleep(0.2)
datos = bytearray(open(sys.argv[1], "rb").read() if os.path.exists(sys.argv[1]) else b"")
# Corre los tiempos de la captura grabada al presente (argv[3], en ns): como en una captura real,
# el correlador espera su margen antes de confirmar, aunque los archivos lleguen desparejos.
desplazar = int(sys.argv[3]) if len(sys.argv) > 3 else 0
if desplazar and len(datos) >= 24:
    orden = "<" if datos[:4] in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1") else ">"
    frac = 10**9 if datos[:4] in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d") else 10**6
    i = 24
    while i + 16 <= len(datos):
        seg, f, incl, orig = struct.unpack(orden + "IIII", datos[i:i + 16])
        ns = seg * 10**9 + f * (10**9 // frac) + desplazar
        struct.pack_into(orden + "II", datos, i, ns // 10**9, (ns % 10**9) // (10**9 // frac))
        i += 16 + incl
os.write(1, bytes(datos))
n = max(0, (len(datos) - 24) // 50)
while True:
    time.sleep(1)
'''


class RedFalsa:
    """Imita RedMininet: los 'tcpdump' reproducen las capturas reales de tests/datos."""

    def __init__(self, plan, directorio_pcap, desplazar_ns=None):
        self.plan = plan
        self.directorio = directorio_pcap
        self.iniciada = False
        self.terminales = []
        self.desplazar_ns = desplazar_ns

    def iniciar(self):
        self.iniciada = True
        if self.desplazar_ns is None:
            # La primera trama grabada pasa a ser "dentro de 0,6 s".
            import time
            primeras = [r.ts_ns for f in os.listdir(self.directorio) if f.endswith('.pcap')
                        for r in list(leer_archivo(os.path.join(self.directorio, f)))[:1]]
            self.desplazar_ns = time.time_ns() + 600_000_000 - min(primeras) if primeras else 0

    def detener(self):
        self.iniciada = False

    def popen(self, nodo_id, argv, **kw):
        intf = argv[argv.index('-i') + 1]
        ruta = os.path.join(self.directorio, intf + '.pcap')
        return subprocess.Popen([sys.executable, '-c', TCPDUMP_FALSO, ruta, intf, str(self.desplazar_ns or 0)], **kw)

    def popen_terminal(self, nodo_id, esclavo):
        import fcntl
        import termios
        return subprocess.Popen(['bash', '--norc', '--noprofile', '-i'], stdin=esclavo, stdout=esclavo,
                                stderr=esclavo, start_new_session=True,
                                preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0),
                                env={'PATH': '/usr/bin:/bin', 'PS1': 'falso$ ', 'TERM': 'dumb'})

    def ping(self, nodo_id, destino, cantidad):
        self.pings = getattr(self, 'pings', []) + [(nodo_id, str(destino))]
        return {'codigo': 0, 'salida': 'ping %s' % destino}

    def ip_de(self, nodo_id):
        intf = self.plan.lab.nodo(nodo_id).interfaz(0)
        return str(intf.ip.ip) if intf is not None and intf.ip is not None else None

    def estado_enlaces(self):
        return {ep.intf: {'enlace': ep.enlace, 'extremo': ep.extremo, 'arriba': True, 'operstate': 'UP'}
                for ep in self.plan.por_intf.values()}

    def ipconfig(self, nodo_id):
        return {'intf': 'x-eth0', 'ip': '10.0.0.1/24', 'gateway': None, 'dns': None, 'mac': '02:00:00:00:02:00'}

    def aplicar_ipconfig(self, nodo_id, modo, ip=None, gateway=None, dns=None):
        self.ipconfigs = getattr(self, 'ipconfigs', []) + [(nodo_id, modo, ip and str(ip), gateway and str(gateway))]
        return {'codigo': 0, 'salida': 'ok'}

    def navegar(self, nodo_id, url):
        return {'codigo': 0, 'http': 200, 'tipo': 'text/html', 'cuerpo': '<h1>%s</h1>' % url, 'truncado': False,
                'error': None}

    def tablas(self, nodo_id):
        return {'arp': [], 'rutas': []}

    def pdu(self, nodo_id, ip, protocolo='icmp', puerto=None, ttl=None, tamano=None, cantidad=1):
        self.pdus = getattr(self, 'pdus', []) + [(nodo_id, str(ip), protocolo, puerto, ttl, tamano, cantidad)]
        if protocolo == 'icmp':
            return {'codigo': 0, 'salida': 'ping %s' % ip, 'resultado': 'respuesta', 'detalle': 'Echo reply'}
        return {'codigo': 1, 'salida': '', 'resultado': 'rechazada', 'detalle': 'RST'}

    def enlace(self, enlace_id, arriba, apagados=()):
        self.enlaces_tocados = getattr(self, 'enlaces_tocados', []) + [(enlace_id, arriba, set(apagados))]

    def energia(self, nodo_id, encendido, enlaces_caidos=()):
        self.energias = getattr(self, 'energias', []) + [(nodo_id, encendido, set(enlaces_caidos))]
        return [eid for eid, par in self.plan.enlaces.items() for ep in par if ep.nodo == nodo_id
                and (not encendido or eid not in enlaces_caidos)]


def escenario_grabado(nombre):
    """(plan, observaciones correlacionadas, estado) de una captura real de tests/datos/<nombre>."""
    import json
    from minired.captura.correlador import Correlador
    directorio = os.path.join(DATOS, nombre)
    with open(os.path.join(directorio, 'lab.json')) as f:
        lab = Lab.model_validate(json.load(f))
    estado = {}
    if os.path.exists(os.path.join(directorio, 'estado.json')):
        with open(os.path.join(directorio, 'estado.json')) as f:
            estado = json.load(f)
    plan = planificar(lab)
    c = Correlador({n.id: n.tipo for n in lab.nodos})
    for o in observaciones_de(directorio, plan):
        c.agregar(o)
    return plan, c.confirmar_todo(), estado
