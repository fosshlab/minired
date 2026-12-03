"""Correcciones de la auditoría en el runtime, sin root: rutas guardadas al bajar enlaces (C1),
procesos que vencen (S4), lectura acotada del navegador (S3) y tshark sin preexec_fn (S5)."""

import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from minired.captura import disector
from minired.modelo.a_mininet import ExtremoPlan
from minired.modelo.topologia import TipoNodo
from minired.runtime import edunet
from minired.runtime.edunet import ErrorRed, RedMininet, argv_ruta, rutas_manuales


# --- C1: rutas a partir de `ip -j -4 route` ---------------------------------

# Salida grabada de `ip -j -4 route` en una PC cuyo vecino está caído (marca linkdown).
GRABADA = [
    {'dst': 'default', 'gateway': '10.0.0.1', 'dev': 'pc1-eth0', 'flags': ['linkdown']},
    {'dst': '10.0.0.0/24', 'dev': 'pc1-eth0', 'protocol': 'kernel', 'scope': 'link',
     'prefsrc': '10.0.0.10', 'flags': ['linkdown']},
    {'dst': '10.9.0.0/16', 'gateway': '10.0.0.2', 'dev': 'pc1-eth0', 'metric': 50, 'flags': ['onlink']},
    {'dst': '10.8.0.0/16', 'gateway': '10.0.0.3', 'dev': 'pc1-eth0', 'protocol': 'dhcp',
     'prefsrc': '10.0.0.10', 'metric': 1024, 'flags': []},
    {'dst': '10.7.0.0/16', 'gateway': '10.0.0.4', 'dev': 'pc1-eth0', 'protocol': 'static', 'metric': 20,
     'flags': []},
    {'type': 'blackhole', 'dst': '10.6.0.0/16', 'flags': []},
    {'dst': '10.5.0.0/16', 'dev': 'pc1-eth0', 'scope': 'link', 'flags': []},
    {'dst': '10.4.0.0/16', 'flags': [], 'nexthops': [{'gateway': '10.0.0.5', 'dev': 'pc1-eth0'}]},
    {'dst': '192.168.1.0/24', 'gateway': '192.168.9.1', 'dev': 'pc1-eth1', 'dead': True,
     'flags': ['dead', 'linkdown']},
    {'dst': '10.20.0.0/16', 'gateway': '10.0.20.1', 'dev': 'pc1-eth0.20', 'flags': []},
]


def test_rutas_manuales_desde_json_grabado():
    r = rutas_manuales(GRABADA)
    # Sin las de proto kernel/dhcp/static, sin scope link, sin blackhole ni multicamino.
    assert set(r) == {('default', 0), ('10.9.0.0/16', 50), ('192.168.1.0/24', 0), ('10.20.0.0/16', 0)}
    # Las marcas de estado no se copian: `ip route replace ... linkdown` fallaría.
    assert r[('default', 0)] == ('default', 'via', '10.0.0.1', 'dev', 'pc1-eth0')
    assert r[('192.168.1.0/24', 0)] == ('192.168.1.0/24', 'via', '192.168.9.1', 'dev', 'pc1-eth1')
    # onlink y metric sí, porque cambian qué ruta es.
    assert r[('10.9.0.0/16', 50)] == ('10.9.0.0/16', 'via', '10.0.0.2', 'dev', 'pc1-eth0', 'metric', '50',
                                      'onlink')
    for argv in r.values():
        assert not {'linkdown', 'dead', 'proto', 'src'} & set(argv)


def test_rutas_manuales_por_interfaz_incluye_subinterfaces():
    assert set(rutas_manuales(GRABADA, ['pc1-eth0'])) == {('default', 0), ('10.9.0.0/16', 50),
                                                          ('10.20.0.0/16', 0)}
    assert set(rutas_manuales(GRABADA, ['pc1-eth1'])) == {('192.168.1.0/24', 0)}
    assert rutas_manuales(GRABADA, ['pc1-eth9']) == {}
    assert rutas_manuales([], None) == {} and rutas_manuales(['basura', {}], None) == {}


def test_argv_ruta_sin_dev_ni_metrica():
    assert argv_ruta({'dst': '10.1.0.0/16', 'gateway': '10.0.0.1', 'flags': []}) == \
        ('10.1.0.0/16', 'via', '10.0.0.1')


class ProcesoFalso:
    def __init__(self, codigo, salida=b'', error=b''):
        self.returncode, self._salida, self._error, self.args = codigo, salida, error, []

    def communicate(self, timeout=None):
        return self._salida, self._error


class NodoFalso:
    """Un nodo con un kernel de juguete: interfaces arriba/abajo y tabla de rutas en formato JSON.
    Imita lo que importa de Linux: bajar una interfaz borra sus rutas y subirla solo trae la
    conectada; `ip route replace` falla si la interfaz está abajo o si se le pasa una marca."""

    def __init__(self, nombre, intfs):
        self.name = nombre
        self.arriba = {i: True for i, _ in intfs}
        self.redes = dict(intfs)
        self.rutas = [self._conectada(i) for i, _ in intfs]
        self.ordenes = []

    def _conectada(self, intf):
        return {'dst': self.redes[intf], 'dev': intf, 'protocol': 'kernel', 'scope': 'link', 'flags': []}

    def popen(self, argv, **kwargs):
        self.ordenes.append(list(argv))
        if argv[:4] == ['ip', '-j', '-4', 'route']:
            return ProcesoFalso(0, json.dumps(self.rutas).encode())
        if argv[:3] == ['ip', 'link', 'set']:
            intf, estado = argv[4], argv[5]
            self.arriba[intf] = estado == 'up'
            self.rutas = [r for r in self.rutas if r.get('dev') != intf]
            if estado == 'up':
                self.rutas.append(self._conectada(intf))
            return ProcesoFalso(0)
        if argv[:3] == ['ip', 'route', 'replace']:
            resto = argv[3:]
            dev = resto[resto.index('dev') + 1] if 'dev' in resto else None
            if {'linkdown', 'dead'} & set(resto) or (dev is not None and not self.arriba.get(dev)):
                return ProcesoFalso(2, error=b'Error: Nexthop device is not up.')
            metrica = int(resto[resto.index('metric') + 1]) if 'metric' in resto else 0
            self.rutas = [r for r in self.rutas
                          if (r['dst'], r.get('metric', 0)) != (resto[0], metrica)]
            nueva = {'dst': resto[0], 'gateway': resto[2], 'dev': dev, 'flags': []}
            if metrica:
                nueva['metric'] = metrica
            self.rutas.append(nueva)
            return ProcesoFalso(0)
        if argv[:3] == ['ip', 'route', 'del']:
            self.rutas = [r for r in self.rutas if r['dst'] != argv[3]]
            return ProcesoFalso(0)
        return ProcesoFalso(0)      # neigh flush, fdb/flush: sin efecto en las rutas

    def agregar(self, dst, gateway, dev, metrica=None):
        assert self.popen(['ip', 'route', 'replace', dst, 'via', gateway, 'dev', dev]
                          + (['metric', str(metrica)] if metrica else [])).returncode == 0

    def defecto(self):
        return [(r['gateway'], r['dev']) for r in self.rutas if r['dst'] == 'default']


def _ep(enlace, extremo, nodo, tipo, intf):
    return ExtremoPlan(enlace=enlace, extremo=extremo, nodo=nodo, nombre_nodo=nodo, tipo=tipo,
                       intf=intf, ip=None)


@pytest.fixture
def red():
    """pc1 (dos placas) -- e1 -- s1 ; pc1 -- e2 -- s1, sin Mininet."""
    pc1 = NodoFalso('pc1', [('pc1-eth0', '10.0.0.0/24'), ('pc1-eth1', '192.168.9.0/24')])
    s1 = NodoFalso('s1', [('s1-eth1', ''), ('s1-eth2', '')])
    nodos = {'pc1': SimpleNamespace(tipo=TipoNodo.pc, nombre='pc1'),
             's1': SimpleNamespace(tipo=TipoNodo.switch, nombre='s1')}
    plan = SimpleNamespace(
        enlaces={'e1': (_ep('e1', 'a', 'pc1', TipoNodo.pc, 'pc1-eth0'), _ep('e1', 'b', 's1', TipoNodo.switch, 's1-eth1')),
                 'e2': (_ep('e2', 'a', 'pc1', TipoNodo.pc, 'pc1-eth1'), _ep('e2', 'b', 's1', TipoNodo.switch, 's1-eth2'))},
        lab=SimpleNamespace(nodo=lambda i: nodos[i]))
    r = RedMininet(plan)
    r._nodos = {'pc1': pc1, 's1': s1}
    pc1.agregar('default', '10.0.0.1', 'pc1-eth0')
    pc1.agregar('172.16.0.0/16', '192.168.9.1', 'pc1-eth1')
    return r, pc1


def test_apagar_y_encender_repone_y_olvida(red):
    r, pc1 = red
    r.energia('pc1', False)
    assert pc1.defecto() == [] and r._rutas_guardadas['pc1']
    r.energia('pc1', True)
    assert pc1.defecto() == [('10.0.0.1', 'pc1-eth0')]
    assert any(x['dst'] == '172.16.0.0/16' for x in pc1.rutas)
    assert 'pc1' not in r._rutas_guardadas       # la foto se vacía al reponer


def test_gateway_cambiado_no_vuelve_el_viejo(red):
    """El escenario de la auditoría: apagar/encender, cambiar el gateway, bajar/subir el cable."""
    r, pc1 = red
    r.energia('pc1', False)
    r.energia('pc1', True)
    pc1.agregar('default', '10.0.0.254', 'pc1-eth0')
    desde = len(pc1.ordenes)
    r.enlace('e1', False)
    r.enlace('e1', True)
    assert pc1.defecto() == [('10.0.0.254', 'pc1-eth0')]
    reponer = [o for o in pc1.ordenes[desde:] if o[:3] == ['ip', 'route', 'replace'] and o[3] == 'default']
    assert reponer == [['ip', 'route', 'replace', 'default', 'via', '10.0.0.254', 'dev', 'pc1-eth0']]


def test_ruta_borrada_a_mano_no_vuelve(red):
    r, pc1 = red
    r.enlace('e1', False)
    r.enlace('e1', True)
    pc1.popen(['ip', 'route', 'del', 'default'])
    r.enlace('e2', False)
    r.enlace('e2', True)
    assert pc1.defecto() == []


def test_bajar_un_enlace_guarda_solo_lo_de_esa_interfaz(red):
    r, pc1 = red
    r.enlace('e2', False)
    assert list(r._rutas_guardadas['pc1']) == [('172.16.0.0/16', 0)]
    # La ruta de la otra placa no se toca: si el estudiante la borra, no vuelve al subir e2.
    pc1.popen(['ip', 'route', 'del', 'default'])
    r.enlace('e2', True)
    assert pc1.defecto() == [] and any(x['dst'] == '172.16.0.0/16' for x in pc1.rutas)


def test_cable_caido_y_despues_apagado_no_pierde_la_foto(red):
    """Bajar el cable y después apagar: la foto del apagado no borra la del cable (que ya no se ve),
    y al encender con e1 todavía caído la ruta queda pendiente hasta que el cable vuelve."""
    r, pc1 = red
    r.enlace('e1', False)
    r.energia('pc1', False)
    r.energia('pc1', True, enlaces_caidos={'e1'})
    assert pc1.defecto() == []
    assert ('default', 0) in r._rutas_guardadas['pc1']        # falló: sigue pendiente
    assert any(x['dst'] == '172.16.0.0/16' for x in pc1.rutas)  # la de e2 volvió
    r.enlace('e1', True)
    assert pc1.defecto() == [('10.0.0.1', 'pc1-eth0')]
    assert 'pc1' not in r._rutas_guardadas


def test_apagado_y_cable_bajado_y_subido(red):
    """Como test_integracion_pdu_energia: apagado, se baja y se sube su cable, y al encender
    vuelve la ruta por defecto."""
    r, pc1 = red
    r.energia('pc1', False)
    r.enlace('e1', False, apagados={'pc1'})
    r.enlace('e1', True, apagados={'pc1'})
    assert not pc1.arriba['pc1-eth0']
    r.energia('pc1', True)
    assert pc1.defecto() == [('10.0.0.1', 'pc1-eth0')]


def test_linkdown_se_repone_sin_la_marca(red):
    r, pc1 = red
    for x in pc1.rutas:          # el switch de enfrente estaba apagado: rutas con linkdown
        if x.get('dev') == 'pc1-eth0':
            x['flags'] = ['linkdown']
    r.enlace('e1', False)
    r.enlace('e1', True)
    assert pc1.defecto() == [('10.0.0.1', 'pc1-eth0')]


def test_configuracion_ip_nueva_descarta_lo_pendiente(red):
    r, pc1 = red
    r.enlace('e1', False)
    r._olvidar_rutas('pc1', 'pc1-eth0')
    r.enlace('e1', True)
    assert pc1.defecto() == []


# --- S4: procesos que vencen ------------------------------------------------

def test_comunicar_mata_y_espera_al_vencer():
    p = subprocess.Popen(['sleep', '30'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    inicio = time.monotonic()
    with pytest.raises(ErrorRed, match='sleep 30'):
        edunet._comunicar(p, 0.3)
    assert time.monotonic() - inicio < 5
    assert p.returncode is not None and p.returncode < 0        # muerto y cosechado
    with pytest.raises(ProcessLookupError):
        os.kill(p.pid, 0)


def test_comunicar_normal_devuelve_la_salida():
    p = subprocess.Popen(['echo', 'hola'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert edunet._comunicar(p, 5) == (b'hola\n', b'')


def test_ejecutar_convierte_el_vencimiento_en_error_red(monkeypatch):
    real = edunet._comunicar
    monkeypatch.setattr(edunet, '_comunicar', lambda p, timeout, argv=None: real(p, 0.3, argv))
    n = SimpleNamespace(name='h1', popen=lambda argv, **kw: subprocess.Popen(argv, **kw))
    with pytest.raises(ErrorRed, match='sleep 30'):
        RedMininet(None)._ejecutar(n, ['sleep', '30'])


# --- S3: el navegador no junta más que el máximo ----------------------------

def test_leer_acotado_corta_un_flujo_sin_fin():
    p = subprocess.Popen(['yes'], stdout=subprocess.PIPE)
    try:
        datos, truncado = edunet.leer_acotado(p, 100000, 5)
    finally:
        p.kill()
        p.wait()
    assert truncado and len(datos) == 100000 and datos.startswith(b'y\ny\n')


def test_leer_acotado_hasta_eof_y_por_plazo():
    p = subprocess.Popen(['printf', 'abc'], stdout=subprocess.PIPE)
    assert edunet.leer_acotado(p, 3, 5) == (b'abc', False)
    p.wait()
    p = subprocess.Popen(['sleep', '30'], stdout=subprocess.PIPE)
    inicio = time.monotonic()
    assert edunet.leer_acotado(p, 10, 0.3) == (b'', False)
    assert time.monotonic() - inicio < 5
    p.kill()
    p.wait()


def test_separar_marca_curl():
    err = b'curl: (6) Could not resolve host: web.lab\n\n@minired-http 000 \n'
    assert edunet.separar_marca_curl(err) == (0, '', 'curl: (6) Could not resolve host: web.lab')
    assert edunet.separar_marca_curl(b'\n@minired-http 200 text/html; charset=utf-8\n') == \
        (200, 'text/html; charset=utf-8', '')


@pytest.fixture
def servidor_http():
    class Manejador(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == '/flujo':          # sin Content-Length y sin fin
                self.send_response(200)
                self.send_header('Content-Type', 'application/octet-stream')
                self.end_headers()
                try:
                    while True:
                        self.wfile.write(b'x' * 65536)
                except OSError:
                    return
            cuerpo = b'<p>hola</p>' if self.path == '/' else b'a' * 300000
            self.send_response(200 if self.path == '/' else 404)
            self.send_header('Content-Type', 'text/html')
            self.send_header('Content-Length', str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Manejador)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield 'http://127.0.0.1:%d' % srv.server_address[1]
    srv.shutdown()
    srv.server_close()


@pytest.mark.skipif(not shutil.which('curl'), reason='curl no está instalado')
def test_navegar_con_curl_real(servidor_http):
    falsa = SimpleNamespace(popen=lambda nodo, argv, **kw: subprocess.Popen(argv, **kw))
    r = RedMininet.navegar(falsa, 'pc1', servidor_http + '/')
    assert r == {'codigo': 0, 'http': 200, 'tipo': 'text/html', 'cuerpo': '<p>hola</p>',
                 'truncado': False, 'error': None}
    # Más grande que el máximo: se corta, pero llegan el código y el tipo.
    r = RedMininet.navegar(falsa, 'pc1', servidor_http + '/grande', maximo=1000)
    assert (r['codigo'], r['http'], r['truncado'], len(r['cuerpo']), r['error']) == (0, 404, True, 1000, None)
    # Un servidor que manda sin parar: se corta enseguida, no a los 5 s de -m.
    inicio = time.monotonic()
    r = RedMininet.navegar(falsa, 'pc1', servidor_http + '/flujo')
    assert time.monotonic() - inicio < 4
    assert (r['codigo'], r['http'], r['truncado'], len(r['cuerpo'])) == (0, 200, True, 262144)
    # Sin servidor: error de curl, sin la línea de -w.
    r = RedMininet.navegar(falsa, 'pc1', 'http://127.0.0.1:1/')
    assert r['codigo'] != 0 and r['http'] == 0 and r['error'] and '@minired' not in r['error']


# --- S5: tshark baja a nobody sin preexec_fn ---------------------------------

def test_disector_sin_preexec_fn(monkeypatch):
    vistos = {}

    def run(argv, **kw):
        vistos.update(kw)
        return SimpleNamespace(returncode=1, stdout=b'', stderr=b'no')

    monkeypatch.setattr(disector.subprocess, 'run', run)
    monkeypatch.setattr(disector.os, 'geteuid', lambda: 0)
    with pytest.raises(disector.ErrorDisector):
        disector.disecar(0, 1, b'\x00', tshark=sys.executable)
    assert 'preexec_fn' not in vistos
    assert (vistos['user'], vistos['group'], vistos['extra_groups']) == (65534, 65534, [])
    monkeypatch.setattr(disector.os, 'geteuid', lambda: 1000)
    vistos.clear()
    with pytest.raises(disector.ErrorDisector):
        disector.disecar(0, 1, b'\x00', tshark=sys.executable)
    assert not {'preexec_fn', 'user', 'group', 'extra_groups'} & set(vistos)
