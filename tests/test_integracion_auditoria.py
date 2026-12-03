"""Integración con root (VM) de las correcciones de la auditoría que solo se ven en una red real.

- ACL de entrada en la interfaz EXTERIOR de un router con NAT: nftables la evalúa en `forward`
  con el destino ya des-traducido por conntrack; la vista OSI tiene que decir lo mismo.
- Ping dirigido al propio router con una ACL que lo deniega (gancho `input`).
- Tope de la captura: con tráfico intenso no se guarda más de lo permitido y los archivos siguen
  siendo PCAP válidos para tshark.
- Terminal: pegar mucho texto en una terminal cuyo proceso no lee no congela el servidor.
"""

import os
import shutil
import subprocess
import threading
import time

import pytest

pytestmark = pytest.mark.root

if os.geteuid() != 0 or not shutil.which('mnexec'):
    pytest.skip('requiere root y Mininet', allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

from minired.captura.sesion_captura import SesionCaptura  # noqa: E402
from minired.runtime.controlador import Controlador  # noqa: E402
from minired.runtime.edunet import RedMininet  # noqa: E402
from minired.servidor.app import crear_app  # noqa: E402
from minired.servidor.seguridad import Config  # noqa: E402

from escenarios import lab_nat_acl  # noqa: E402
from utiles import lab_3pc  # noqa: E402

TOKEN = 'token-auditoria'
AUTH = {'Authorization': 'Bearer ' + TOKEN}
WS = 'ws://127.0.0.1:8787'
PROTO = ['minired', 'token.' + TOKEN]


def esperar(fn, segundos=10, paso=0.2):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        v = fn()
        if v:
            return v
        time.sleep(paso)
    return fn()


@pytest.fixture
def red(tmp_path):
    ctl = Controlador(RedMininet, directorio_capturas=str(tmp_path))
    app = crear_app(ctl, Config(puerto=8787, token=TOKEN))
    with TestClient(app, base_url='http://127.0.0.1:8787') as c:
        def arrancar(lab):
            assert c.put('/api/lab', json=lab.model_dump(mode='json'), headers=AUTH).status_code == 200
            r = c.post('/api/red/iniciar', headers=AUTH)
            assert r.status_code == 200, r.text
        yield c, ctl, arrancar
        if ctl.estado == 'activa':
            assert c.post('/api/red/detener', headers=AUTH).status_code == 200


def ping(c, nodo, destino, cantidad=1):
    return c.post('/api/nodos/%s/ping' % nodo, json={'destino': destino, 'cantidad': cantidad}, headers=AUTH).json()


def capturar(c, accion, espera=1.0):
    assert c.post('/api/captura/iniciar', headers=AUTH).status_code == 200
    resultado = accion()
    time.sleep(espera)
    estado = c.post('/api/captura/detener', headers=AUTH).json()
    items = c.get('/api/captura/observaciones', headers=AUTH).json()['items']
    return resultado, items, estado


def osi(c, obs):
    r = c.get('/api/captura/observaciones/%s/osi' % obs['id'], headers=AUTH)
    assert r.status_code == 200, r.text
    return r.json()


def lab_acl_exterior():
    """NAT de siempre, sin la ACL interior y con una ACL en la interfaz EXTERIOR que solo deja
    entrar lo que va a 10.40.0.1: el eco de vuelta a n1 pasa y el de n2 no."""
    lab = lab_nat_acl()
    router = next(n for n in lab.nodos if n.nombre == 'nr')
    datos = lab.model_dump(mode='json')
    for n in datos['nodos']:
        if n['id'] == router.id:
            n['interfaces'][0]['acl_entrada'] = []
            n['interfaces'][1]['acl_entrada'] = [
                {'accion': 'permitir', 'protocolo': 'ip', 'destino': '10.40.0.1/32'}]
    return type(lab).model_validate(datos)


def test_acl_exterior_con_nat_coincide_con_nftables(red):
    c, _, arrancar = red
    arrancar(lab_acl_exterior())
    assert esperar(lambda: ping(c, 'n1', '203.0.113.10')['codigo'] == 0, 8)

    # n1: la respuesta vuelve a 203.0.113.1, pero la ACL (en forward) ve 10.40.0.1 y la deja pasar.
    res, items, _ = capturar(c, lambda: ping(c, 'n1', '203.0.113.10'))
    assert res['codigo'] == 0
    vuelta = next(o for o in items if o['nodo'] == 'r' and o['resumen'].get('icmp', {}).get('tipo') == 0)
    v = osi(c, vuelta)
    assert v['resultado'] == 'traducido', v['decisiones']
    assert any('10.40.0.1' in d['texto'] and 'conntrack' in d['texto'] for d in v['decisiones']), v['decisiones']

    # n2: nftables descarta la respuesta (la ACL evalúa 10.40.0.2) y la vista OSI lo explica igual.
    res, items, _ = capturar(c, lambda: ping(c, 'n2', '203.0.113.10'))
    assert res['codigo'] != 0
    vuelta = next(o for o in items if o['nodo'] == 'r' and o['resumen'].get('icmp', {}).get('tipo') == 0)
    v = osi(c, vuelta)
    assert v['resultado'] == 'descartado' and v['salidas'] == [], v['decisiones']
    assert any('10.40.0.2' in d['texto'] for d in v['decisiones']), v['decisiones']


def test_ping_al_router_denegado_por_la_acl(red):
    c, _, arrancar = red
    arrancar(lab_nat_acl())                       # regla 1: denegar icmp desde 10.40.0.2/32
    assert esperar(lambda: ping(c, 'n1', '10.40.0.254')['codigo'] == 0, 8)
    res, items, _ = capturar(c, lambda: ping(c, 'n2', '10.40.0.254'))
    assert res['codigo'] != 0                     # nftables lo descarta en input
    eco = next(o for o in items if o['nodo'] == 'r' and o['resumen'].get('icmp', {}).get('tipo') == 8)
    v = osi(c, eco)
    assert v['resultado'] == 'descartado', v['decisiones']
    assert any('regla 1' in d['texto'] for d in v['decisiones']), v['decisiones']
    res, items, _ = capturar(c, lambda: ping(c, 'n1', '10.40.0.254'))
    assert res['codigo'] == 0
    eco = next(o for o in items if o['nodo'] == 'r' and o['resumen'].get('icmp', {}).get('tipo') == 8)
    assert osi(c, eco)['resultado'] in ('respondido', 'entregado')


def test_tope_de_captura_con_trafico_intenso(red, monkeypatch):
    monkeypatch.setattr(SesionCaptura, 'MAX_BYTES', 2 * 1024 * 1024)
    c, ctl, arrancar = red
    arrancar(lab_3pc(('ta1', 'ta2', 'ta3'), 'tas'))
    assert esperar(lambda: ping(c, 'pc1', '10.0.0.2')['codigo'] == 0, 8)
    assert c.post('/api/captura/iniciar', headers=AUTH).status_code == 200
    p = ctl.red.popen('pc1', ['ping', '-f', '-c', '20000', '-s', '1000', '10.0.0.2'],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    p.wait(60)
    estado = c.get('/api/estado', headers=AUTH).json()['captura']
    assert estado['limite_alcanzado'] is True, estado
    assert estado['bytes_guardados'] <= 2 * 1024 * 1024
    directorio = ctl.captura.directorio
    en_disco = sum(os.path.getsize(os.path.join(directorio, f)) for f in os.listdir(directorio) if f.endswith('.pcap'))
    assert en_disco <= 2 * 1024 * 1024 + 64 * 1024
    for f in os.listdir(directorio):
        if f.endswith('.pcap'):
            r = subprocess.run(['tshark', '-r', os.path.join(directorio, f), '-c', '1'],
                               capture_output=True, text=True)
            assert r.returncode == 0 and 'cut short' not in r.stderr, (f, r.stderr)
    r = c.get('/api/captura/pcap', headers=AUTH)
    assert r.status_code == 200 and len(r.content) > 0
    c.post('/api/captura/detener', headers=AUTH)


def test_pegar_mucho_texto_en_una_terminal_que_no_lee(red):
    c, _, arrancar = red
    arrancar(lab_3pc(('tb1', 'tb2', 'tb3'), 'tbs'))
    with c.websocket_connect(WS + '/ws/terminal/pc1', headers={'origin': 'http://127.0.0.1:8787'},
                             subprotocols=PROTO) as ws:
        ws.send_bytes(b'sleep 20\n')
        time.sleep(0.5)
        respuestas = []

        def api_responde():
            t0 = time.monotonic()
            r = c.get('/api/estado', headers=AUTH)
            respuestas.append((r.status_code, time.monotonic() - t0))
        bloque = (b'x' * 1000 + b'\n') * 64
        for _ in range(20):                                  # ~1,3 MB que nadie lee
            ws.send_bytes(bloque)
        hilo = threading.Thread(target=api_responde)
        hilo.start()
        hilo.join(10)
        assert respuestas and respuestas[0][0] == 200 and respuestas[0][1] < 5, respuestas
        salida = b''
        limite = time.monotonic() + 5
        while b'no est' not in salida and time.monotonic() < limite:
            salida += ws.receive_bytes()
        assert b'minired:' in salida
