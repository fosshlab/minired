import json
import os
import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from minired.runtime.controlador import Controlador
from minired.servidor.app import crear_app
from minired.servidor.seguridad import Config

from utiles import DATOS, RedFalsa, lab_3pc

TOKEN = 'secreto-de-prueba'
BASE = 'http://127.0.0.1:8787'
ORIGEN = 'http://127.0.0.1:8787'
AUTH = {'Authorization': 'Bearer ' + TOKEN}
WS_PROTO = ['minired', 'token.' + TOKEN]


@pytest.fixture
def cliente(tmp_path):
    ctl = Controlador(lambda plan: RedFalsa(plan, os.path.join(DATOS, 'lan_3pc_ping')),
                      directorio_capturas=str(tmp_path))
    app = crear_app(ctl, Config(puerto=8787, token=TOKEN))
    with TestClient(app, base_url=BASE) as c:
        yield c


def lab_json():
    return lab_3pc().model_dump(mode='json')


# --- seguridad ---------------------------------------------------------------

def test_api_exige_token(cliente):
    assert cliente.get('/api/estado').status_code == 401
    assert cliente.get('/api/estado', headers={'Authorization': 'Bearer otro'}).status_code == 401
    assert cliente.get('/api/estado', headers=AUTH).status_code == 200


def test_api_rechaza_origen_ajeno(cliente):
    r = cliente.post('/api/red/iniciar', headers={**AUTH, 'Origin': 'http://malo.example'})
    assert r.status_code == 403


def test_host_ajeno_rechazado(cliente):
    # DNS rebinding: un dominio que resuelve a 127.0.0.1 manda otro Host
    r = cliente.get('/api/estado', headers={**AUTH, 'Host': 'malo.example:8787'})
    assert r.status_code == 403


def test_ws_exige_origen_y_token(cliente):
    for headers, proto in [({'origin': 'http://malo.example'}, WS_PROTO),
                           ({}, WS_PROTO),
                           ({'origin': ORIGEN}, ['minired', 'token.otro']),
                           ({'origin': ORIGEN}, ['minired'])]:
        with pytest.raises(WebSocketDisconnect) as e:
            with cliente.websocket_connect('ws://127.0.0.1:8787/ws/eventos', headers=headers, subprotocols=proto) as ws:
                ws.receive_json()
        assert e.value.code == 4403
    with cliente.websocket_connect('ws://127.0.0.1:8787/ws/eventos', headers={'origin': ORIGEN}, subprotocols=WS_PROTO) as ws:
        assert ws.receive_json()['estado'] == 'diseño'


def test_cabeceras_de_seguridad(cliente):
    r = cliente.get('/api/estado', headers=AUTH)
    assert "frame-ancestors 'none'" in r.headers['content-security-policy']
    assert r.headers['x-content-type-options'] == 'nosniff'
    assert 'access-control-allow-origin' not in r.headers


@pytest.mark.parametrize('cambio', [
    lambda d: d['nodos'][1].update(nombre='pc1;reboot'),
    lambda d: d['nodos'][1]['interfaces'][0].update(ip='10.0.0.1/24; id'),
    lambda d: d['nodos'][1].update(gateway='$(id)'),
    lambda d: d['nodos'][1].update(cmd='id'),
])
def test_lab_con_inyeccion_rechazado(cliente, cambio):
    datos = lab_json()
    cambio(datos)
    r = cliente.put('/api/lab', json=datos, headers=AUTH)
    assert r.status_code == 422
    assert r.json()['errores']


def test_validar_en_espanol(cliente):
    datos = lab_json()
    datos['nodos'][1]['interfaces'][0]['ip'] = '10.0.0.0/24'
    r = cliente.post('/api/lab/validar', json=datos, headers=AUTH).json()
    assert r['ok'] is False
    assert any('dirección de red' in e for e in r['errores'])
    datos['nodos'][1]['nombre'] = 'PC1'
    r = cliente.post('/api/lab/validar', json=datos, headers=AUTH).json()
    assert any(e.startswith('PC1 nombre: formato inválido') for e in r['errores'])


def test_rutas_con_ids_invalidos(cliente):
    assert cliente.post('/api/nodos/x;y/ping', json={'destino': '10.0.0.2'}, headers=AUTH).status_code == 422
    assert cliente.get('/api/captura/observaciones/../../etc/capas', headers=AUTH).status_code == 404


# --- ciclo de vida y captura (con capturas reales reproducidas) -------------

def test_ciclo_completo_con_captura(cliente):
    assert cliente.post('/api/red/iniciar', headers=AUTH).status_code == 409   # lab vacío
    assert cliente.put('/api/lab', json=lab_json(), headers=AUTH).json() == {'ok': True}
    with cliente.websocket_connect('ws://127.0.0.1:8787/ws/eventos', headers={'origin': ORIGEN}, subprotocols=WS_PROTO) as ws:
        assert ws.receive_json()['estado'] == 'diseño'
        r = cliente.post('/api/red/iniciar', headers=AUTH)
        assert r.status_code == 200 and r.json()['estado'] == 'activa'
        assert r.json()['enlaces']['e2'] == {'a': 'xa2-eth0', 'b': 'xs1-eth2'}
        assert cliente.put('/api/lab', json=lab_json(), headers=AUTH).status_code == 409
        estados = [ws.receive_json()['estado'], ws.receive_json()['estado']]
        assert estados == ['iniciando', 'activa']

        assert cliente.post('/api/captura/iniciar', headers=AUTH).status_code == 200
        items = []
        limite = time.monotonic() + 5
        while len(items) < 9 and time.monotonic() < limite:
            msg = ws.receive_json()
            if msg['tipo'] == 'observaciones':
                items += msg['items']
        assert len(items) == 9
    assert {o['confianza'] for o in items} == {'alta'}
    paquetes = {}
    for o in items:
        paquetes.setdefault(o['paquete'], []).append(o)
    arp = next(v for v in paquetes.values() if v[0]['resumen']['protocolo'] == 'arp')
    assert sorted(o['enlace'] for o in arp) == ['e1', 'e2', 'e3']
    eco = next(v for v in paquetes.values() if v[0]['resumen'].get('icmp', {}).get('tipo') == 8)
    assert [(o['enlace'], o['hacia']) for o in eco] == [('e1', 'b'), ('e2', 'a')]

    r = cliente.post('/api/captura/detener', headers=AUTH).json()
    assert r['activa'] is False
    assert {c['caidos_kernel'] for c in r['capturadores']} == {0}

    lista = cliente.get('/api/captura/observaciones?desde=3', headers=AUTH).json()
    assert [o['id'] for o in lista['items']] == [o['id'] for o in items[3:]]
    assert [int(o['ts_ns']) for o in items] == sorted(int(o['ts_ns']) for o in items)

    # Vista OSI estilo Packet Tracer del ARP en el switch (inundación).
    osi = cliente.get('/api/captura/observaciones/%s/osi' % arp[0]['id'], headers=AUTH)
    assert osi.status_code == 200, osi.text
    assert osi.json()['resultado'] == 'inundado' and len(osi.json()['salidas']) == 2
    assert osi.json()['origen']['dispositivo'] == 'pc1'
    assert cliente.get('/api/captura/observaciones/o999/osi', headers=AUTH).status_code == 404

    pcap = cliente.get('/api/captura/pcap', headers=AUTH)
    assert pcap.status_code == 200 and pcap.content[:4] == b'\x0a\x0d\x0d\x0a'
    assert pcap.content.count(b'minired o') == 9

    assert cliente.post('/api/red/detener', headers=AUTH).json()['estado'] == 'diseño'
    assert cliente.get('/api/captura/observaciones', headers=AUTH).status_code == 404


def test_terminal_pty(cliente):
    cliente.put('/api/lab', json=lab_json(), headers=AUTH)
    cliente.post('/api/red/iniciar', headers=AUTH)
    with pytest.raises(WebSocketDisconnect) as e:
        with cliente.websocket_connect('ws://127.0.0.1:8787/ws/terminal/sw', headers={'origin': ORIGEN},
                                       subprotocols=WS_PROTO) as ws:
            ws.receive_bytes()
    assert e.value.code == 4404
    with cliente.websocket_connect('ws://127.0.0.1:8787/ws/terminal/pc1', headers={'origin': ORIGEN},
                                   subprotocols=WS_PROTO) as ws:
        ws.send_text('{"tipo": "resize", "filas": 30, "columnas": 100}')
        ws.send_bytes(b'echo $((6*7)); stty size\n')
        salida = b''
        limite = time.monotonic() + 5
        while (b'42' not in salida or b'30 100' not in salida) and time.monotonic() < limite:
            salida += ws.receive_bytes()
        assert b'42' in salida and b'30 100' in salida
    ctl = cliente.app.state.controlador
    assert ctl.terminales == set()


def test_ws_eventos_libera_al_desconectar(cliente):
    ctl = cliente.app.state.controlador
    with cliente.websocket_connect('ws://127.0.0.1:8787/ws/eventos', headers={'origin': ORIGEN},
                                   subprotocols=WS_PROTO) as ws:
        ws.receive_json()
        assert len(ctl.bus.colas) == 1
    limite = time.monotonic() + 3
    while ctl.bus.colas and time.monotonic() < limite:
        time.sleep(0.05)
    assert ctl.bus.colas == set()


def test_bajar_y_subir_enlace(cliente):
    """Regresión: un Path compartido hacía que esta ruta respondiera siempre 422."""
    assert cliente.put('/api/lab', json=lab_json(), headers=AUTH).status_code == 200
    r = cliente.post('/api/enlaces/e1/estado', json={'arriba': False}, headers=AUTH)
    assert r.status_code == 409                                    # red detenida
    assert cliente.post('/api/red/iniciar', headers=AUTH).status_code == 200
    r = cliente.post('/api/enlaces/e1/estado', json={'arriba': False}, headers=AUTH)
    assert r.status_code == 200, r.text
    assert cliente.get('/api/estado', headers=AUTH).json()['enlaces_caidos'] == ['e1']
    assert cliente.post('/api/enlaces/e9/estado', json={'arriba': False}, headers=AUTH).status_code == 404
    assert cliente.post('/api/enlaces/e1/estado', json={'arriba': True}, headers=AUTH).status_code == 200
    assert cliente.get('/api/estado', headers=AUTH).json()['enlaces_caidos'] == []
    cliente.post('/api/enlaces/e2/estado', json={'arriba': False}, headers=AUTH)
    assert cliente.post('/api/red/detener', headers=AUTH).json()['enlaces_caidos'] == []


# --- funciones estilo Packet Tracer (validación y rutas, sin root) -------------

def test_pdu_simple_ipconfig_navegador_y_tablas(cliente):
    lab = lab_json()
    lab['pdus'] = [{'id': 'u1', 'origen': 'pc1', 'destino': 'pc2'}]
    lab['notas'] = [{'id': 'nota1', 'x': 0, 'y': 0, 'texto': 'consigna'}]
    assert cliente.put('/api/lab', json=lab, headers=AUTH).status_code == 200
    assert cliente.get('/api/lab', headers=AUTH).json()['pdus'][0]['destino'] == 'pc2'
    assert cliente.get('/api/enlaces/estado', headers=AUTH).json() == {}         # red detenida
    assert cliente.post('/api/pdus/disparar', json={'origen': 'pc1', 'destino': 'pc2'}, headers=AUTH).status_code == 409
    assert cliente.post('/api/red/iniciar', headers=AUTH).status_code == 200

    r = cliente.post('/api/pdus/disparar', json={'origen': 'pc1', 'destino': 'pc2'}, headers=AUTH)
    assert r.status_code == 200 and r.json()['ip'] == '10.0.0.2' and r.json()['exito'] is True
    r = cliente.post('/api/pdus/disparar', json={'origen': 'pc1', 'destino': 'sw'}, headers=AUTH)
    assert r.status_code == 409 and 'switch' in r.json()['detalle']
    assert cliente.post('/api/pdus/disparar', json={'origen': 'pc1', 'destino': 'zz'}, headers=AUTH).status_code == 404
    assert cliente.post('/api/pdus/disparar', json={'origen': 'pc1;x', 'destino': 'pc2'}, headers=AUTH).status_code == 422

    luces = cliente.get('/api/enlaces/estado', headers=AUTH).json()
    assert luces['xs1-eth2'] == {'enlace': 'e2', 'extremo': 'b', 'arriba': True, 'operstate': 'UP'}

    url = '/api/nodos/pc2/ipconfig'
    assert cliente.get(url, headers=AUTH).json()['dhcp_en_diseno'] is False
    assert cliente.post(url, json={'modo': 'estatica', 'ip': '10.0.0.9/24', 'gateway': '10.0.0.254',
                                   'dns': '10.0.0.53'}, headers=AUTH).status_code == 200
    for malo, texto in [({'modo': 'estatica'}, 'hace falta la dirección IP'),
                        ({'modo': 'estatica', 'ip': '10.0.0.9'}, 'falta el prefijo'),
                        ({'modo': 'estatica', 'ip': '10.0.0.9/24', 'gateway': '10.9.9.1'}, 'no está en la red'),
                        ({'modo': 'estatica', 'ip': '10.0.0.0/24'}, 'dirección de red'),
                        ({'modo': 'magia'}, '')]:
        r = cliente.post(url, json=malo, headers=AUTH)
        assert r.status_code == 422 and texto in json.dumps(r.json(), ensure_ascii=False), (malo, r.json())
    assert cliente.post('/api/nodos/sw/ipconfig', json={'modo': 'dhcp'}, headers=AUTH).status_code == 409

    nav = '/api/nodos/pc1/navegar'
    r = cliente.post(nav, json={'url': 'http://web.lab/index.html?x=1'}, headers=AUTH)
    assert r.status_code == 200 and r.json()['http'] == 200
    for url_mala in ('file:///etc/passwd', 'https://x', 'http://user:clave@x/', 'http://x/ y', 'http://$(id)/',
                     'http://x/\n'):
        assert cliente.post(nav, json={'url': url_mala}, headers=AUTH).status_code == 422, url_mala
    assert cliente.get('/api/nodos/pc1/tablas', headers=AUTH).json() == {'arp': [], 'rutas': []}
    assert cliente.post('/api/red/detener', headers=AUTH).status_code == 200


def test_pdu_complejo_y_energia(cliente):
    assert cliente.put('/api/lab', json=lab_json(), headers=AUTH).status_code == 200
    assert cliente.post('/api/nodos/pc1/energia', json={'encendido': False}, headers=AUTH).status_code == 409
    assert cliente.post('/api/red/iniciar', headers=AUTH).status_code == 200

    pdu = '/api/pdus/disparar'
    r = cliente.post(pdu, json={'origen': 'pc1', 'destino': 'pc2', 'protocolo': 'tcp', 'puerto': 80}, headers=AUTH)
    assert r.status_code == 200 and r.json()['exito'] is False and r.json()['resultado'] == 'rechazada'
    r = cliente.post(pdu, json={'origen': 'pc1', 'destino': 'pc2', 'ttl': 1, 'tamano': 100, 'cantidad': 2}, headers=AUTH)
    assert r.status_code == 200 and r.json()['exito'] is True
    for malo in ({'protocolo': 'tcp'}, {'protocolo': 'udp', 'puerto': 0}, {'protocolo': 'icmp', 'puerto': 80},
                 {'protocolo': 'tcp', 'puerto': 80, 'cantidad': 3}, {'ttl': 0}, {'ttl': 256}, {'tamano': 5000},
                 {'protocolo': 'sctp', 'puerto': 1}, {'protocolo': 'udp', 'puerto': '53;id'}):
        r = cliente.post(pdu, json={'origen': 'pc1', 'destino': 'pc2', **malo}, headers=AUTH)
        assert r.status_code == 422, malo

    # Apagar pc2: estado publicado, el Escritorio y la terminal no abren, un PDU DESDE pc2 falla sin salir.
    r = cliente.post('/api/nodos/pc2/energia', json={'encendido': False}, headers=AUTH)
    assert r.status_code == 200 and r.json()['apagados'] == ['pc2']
    assert cliente.get('/api/estado', headers=AUTH).json()['apagados'] == ['pc2']
    r = cliente.get('/api/nodos/pc2/ipconfig', headers=AUTH)
    assert r.status_code == 409 and 'apagado' in r.json()['detalle']
    r = cliente.post(pdu, json={'origen': 'pc2', 'destino': 'pc1'}, headers=AUTH)
    assert r.json()['exito'] is False and r.json()['resultado'] == 'origen_apagado'
    # Bajar y subir el enlace de pc2 con pc2 apagado: al subir, su punta no se toca.
    assert cliente.post('/api/enlaces/e2/estado', json={'arriba': True}, headers=AUTH).status_code == 200
    assert cliente.post('/api/nodos/pc2/energia', json={'encendido': True}, headers=AUTH).json()['apagados'] == []
    assert cliente.post('/api/nodos/zz/energia', json={'encendido': True}, headers=AUTH).status_code == 404
    assert cliente.post('/api/red/detener', headers=AUTH).status_code == 200
    assert cliente.get('/api/estado', headers=AUTH).json()['apagados'] == []
