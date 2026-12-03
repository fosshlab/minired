"""Modo alojado: VM descartable detrás de un proxy HTTPS (escucha, Host, Origin, token y vencimiento)."""

import os

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from minired import __main__ as cli
from minired import i18n
from minired.runtime.controlador import Controlador
from minired.servidor.app import crear_app
from minired.servidor.seguridad import (Config, direccion_escucha, host_permitido, politica_contenido,
                                        token_de_entorno)

from utiles import DATOS, RedFalsa, lab_3pc

TOKEN = 'a' * 40
AUTH = {'Authorization': 'Bearer ' + TOKEN}
WS_PROTO = ['minired', 'token.' + TOKEN]
NOMBRE = 'minired.fosshlab.org'
ORIGEN = 'https://' + NOMBRE
VENCE = 1_900_000_000


@pytest.fixture(autouse=True)
def castellano_al_terminar():
    yield
    i18n.fijar_por_defecto('es')     # main() toma el idioma de LANG


class Reloj:
    def __init__(self, ahora):
        self.ahora = ahora

    def __call__(self):
        return self.ahora


def crear(tmp_path, reloj=None, vence=None):
    ctl = Controlador(lambda plan: RedFalsa(plan, os.path.join(DATOS, 'lan_3pc_ping')),
                      directorio_capturas=str(tmp_path))
    config = Config(puerto=8787, token=TOKEN, origenes_extra=[ORIGEN], hosts_extra=[NOMBRE],
                    vence=vence, reloj=reloj or Reloj(VENCE - 3600))
    return ctl, crear_app(ctl, config)


@pytest.fixture
def alojado(tmp_path):
    ctl, app = crear(tmp_path)
    with TestClient(app, base_url=ORIGEN) as c:
        yield c


# --- Host y Origin -----------------------------------------------------------

def test_host_y_origen_del_proxy_aceptados(alojado):
    r = alojado.post('/api/lab/validar', json=lab_3pc().model_dump(mode='json'),
                     headers={**AUTH, 'Origin': ORIGEN})
    assert r.status_code == 200 and r.json()['ok']
    # los de siempre siguen permitidos
    assert alojado.get('/api/estado', headers={**AUTH, 'Host': '127.0.0.1:8787'}).status_code == 200
    # mayúsculas en Host: el nombre no distingue
    assert alojado.get('/api/estado', headers={**AUTH, 'Host': 'MiniRed.FossHLab.org'}).status_code == 200


def test_host_y_origen_ajenos_rechazados(alojado):
    assert alojado.get('/api/estado', headers={**AUTH, 'Host': 'otro.fosshlab.org'}).status_code == 403
    assert alojado.get('/api/estado', headers={**AUTH, 'Host': NOMBRE + ':444'}).status_code == 403
    # el origen http (sin TLS) del mismo nombre no es el configurado
    r = alojado.post('/api/red/iniciar', headers={**AUTH, 'Origin': 'http://' + NOMBRE})
    assert r.status_code == 403
    # sin token no alcanza con venir del proxy
    assert alojado.get('/api/estado', headers={'Origin': ORIGEN}).status_code == 401


def test_x_forwarded_no_cambia_nada(alojado):
    cab = {**AUTH, 'Host': 'malo.example', 'X-Forwarded-Host': NOMBRE, 'X-Forwarded-Proto': 'https'}
    assert alojado.get('/api/estado', headers=cab).status_code == 403


def test_ws_por_wss_con_origen_https(alojado):
    url = 'wss://%s/ws/eventos' % NOMBRE
    with alojado.websocket_connect(url, headers={'origin': ORIGEN}, subprotocols=WS_PROTO) as ws:
        assert ws.receive_json()['estado'] == 'diseño'
    for headers, proto in [({'origin': 'http://' + NOMBRE}, WS_PROTO), ({}, WS_PROTO),
                           ({'origin': ORIGEN}, ['minired', 'token.' + 'b' * 40])]:
        with pytest.raises(WebSocketDisconnect) as e:
            with alojado.websocket_connect(url, headers=headers, subprotocols=proto) as ws:
                ws.receive_json()
        assert e.value.code == 4403


def test_csp_permite_wss_del_mismo_nombre(alojado):
    csp = alojado.get('/api/estado', headers=AUTH).headers['content-security-policy']
    assert "connect-src 'self'" in csp and 'wss://' + NOMBRE in csp
    assert "frame-ancestors 'none'" in csp
    # sin modo alojado no aparece ningún wss
    assert 'wss:' not in politica_contenido(Config(puerto=8787, token=TOKEN))


# --- validaciones de la línea de comandos -----------------------------------

def test_direccion_escucha():
    assert direccion_escucha('127.0.0.1') == ('127.0.0.1', True)
    assert direccion_escucha('10.20.0.5') == ('10.20.0.5', False)
    assert direccion_escucha('0.0.0.0') == ('0.0.0.0', False)
    for malo in ('::1', 'localhost', '10.0.0', '10.0.0.1/24', ''):
        with pytest.raises(ValueError):
            direccion_escucha(malo)


def test_host_permitido():
    assert host_permitido('MiniRed.fosshlab.org') == NOMBRE
    assert host_permitido('lab.example:8443') == 'lab.example:8443'
    for malo in ('', 'a b', 'x/y', 'user@host', '-malo', 'host:abc'):
        with pytest.raises(ValueError):
            host_permitido(malo)


def test_token_de_entorno():
    assert token_de_entorno('T', {'T': TOKEN}) == TOKEN
    for entorno in ({}, {'T': ''}, {'T': 'corto'}, {'T': 'a' * 31}, {'T': 'a' * 31 + ' '},
                    {'T': 'a' * 40 + '/'}):
        with pytest.raises(ValueError):
            token_de_entorno('T', entorno)


@pytest.mark.parametrize('argumentos', [
    ['--token-env', 'MINIRED_TOKEN_PRUEBA'],                     # variable inexistente
    ['--escuchar', 'cualquiera'],
    ['--host', 'a b'],
    ['--vence', '1000'],                                         # ya pasó
])
def test_cli_rechaza_opciones_invalidas(argumentos, monkeypatch):
    monkeypatch.delenv('MINIRED_TOKEN_PRUEBA', raising=False)
    with pytest.raises(SystemExit) as e:
        cli.main(['gui', *argumentos])
    assert e.value.code == 2


def test_cli_rechaza_token_corto(monkeypatch):
    monkeypatch.setenv('MINIRED_TOKEN_PRUEBA', 'x' * 31)
    with pytest.raises(SystemExit):
        cli.main(['gui', '--token-env', 'MINIRED_TOKEN_PRUEBA'])


def test_cli_modo_alojado_completo(monkeypatch, capsys):
    import uvicorn
    lanzado = {}
    monkeypatch.setenv('MINIRED_TOKEN_PRUEBA', TOKEN)
    monkeypatch.setattr(os, 'geteuid', lambda: 0)
    monkeypatch.setattr(os, 'umask', lambda m: 0o022)
    monkeypatch.setattr(uvicorn, 'run', lambda app, host, port, **kw: lanzado.update(app=app, host=host, port=port, **kw))
    assert cli.main(['gui', '--escuchar', '10.20.0.5', '--puerto', '8787', '--host', NOMBRE,
                     '--origen-extra', ORIGEN, '--token-env', 'MINIRED_TOKEN_PRUEBA', '--vence', str(VENCE)]) == 0
    assert lanzado['host'] == '10.20.0.5' and lanzado['port'] == 8787 and lanzado['proxy_headers'] is False
    config = lanzado['app'].state.config
    assert config.token == TOKEN and config.vence == VENCE
    assert NOMBRE in config.hosts and ORIGEN in config.origenes
    assert 'MINIRED_TOKEN_PRUEBA' not in os.environ     # no lo heredan las terminales
    salida = capsys.readouterr()
    assert TOKEN not in salida.out + salida.err
    assert '10.20.0.5' in salida.err                     # aviso: no es loopback


def test_cli_por_defecto_solo_loopback_sin_aviso(monkeypatch, capsys):
    import uvicorn
    lanzado = {}
    monkeypatch.setattr(os, 'geteuid', lambda: 0)
    monkeypatch.setattr(os, 'umask', lambda m: 0o022)
    monkeypatch.setattr(uvicorn, 'run', lambda app, host, port, **kw: lanzado.update(app=app, host=host))
    assert cli.main(['gui']) == 0
    assert lanzado['host'] == '127.0.0.1'
    assert lanzado['app'].state.config.vence is None
    assert capsys.readouterr().err == ''


# --- vencimiento de la sesión ----------------------------------------------

def test_estado_informa_vencimiento(tmp_path):
    reloj = Reloj(VENCE - 600)
    ctl, app = crear(tmp_path, reloj, VENCE)
    with TestClient(app, base_url=ORIGEN) as c:
        r = c.get('/api/estado', headers=AUTH).json()
        assert r['vence'] == VENCE and r['ahora'] == VENCE - 600
    ctl, app = crear(tmp_path)
    with TestClient(app, base_url=ORIGEN) as c:
        assert c.get('/api/estado', headers=AUTH).json()['vence'] is None


def test_al_vencer_se_detiene_la_red_y_responde_410(tmp_path):
    reloj = Reloj(VENCE - 60)
    ctl, app = crear(tmp_path, reloj, VENCE)
    with TestClient(app, base_url=ORIGEN) as c:
        assert c.put('/api/lab', json=lab_3pc().model_dump(mode='json'), headers=AUTH).status_code == 200
        assert c.post('/api/red/iniciar', headers=AUTH).status_code == 200
        assert ctl.estado == 'activa'

        reloj.ahora = VENCE
        # sin token sigue siendo 401: el vencimiento no se informa a cualquiera
        assert c.post('/api/red/detener').status_code == 401
        r = c.post('/api/red/iniciar', headers={**AUTH, 'X-Idioma': 'en'})
        assert r.status_code == 410 and r.json()['detalle'] == 'the lab session has ended: the network was stopped'
        assert ctl.estado == 'diseño' and ctl.red is None
        assert c.put('/api/lab', json=lab_3pc().model_dump(mode='json'), headers=AUTH).status_code == 410
        # leer sigue permitido: la interfaz ve que la sesión terminó
        r = c.get('/api/estado', headers=AUTH).json()
        assert r['estado'] == 'diseño' and r['ahora'] >= r['vence']
        # tampoco se abren terminales
        with pytest.raises(WebSocketDisconnect) as e:
            with c.websocket_connect('wss://%s/ws/terminal/pc1' % NOMBRE, headers={'origin': ORIGEN},
                                     subprotocols=WS_PROTO) as ws:
                ws.receive_bytes()
        assert e.value.code == 4410


def test_vigia_detiene_la_red_sin_pedidos(tmp_path, monkeypatch):
    import time

    from minired.servidor import app as modulo_app
    monkeypatch.setattr(modulo_app, 'REVISION_VENCIMIENTO', 0.05)
    reloj = Reloj(VENCE - 60)
    ctl, app = crear(tmp_path, reloj, VENCE)
    with TestClient(app, base_url=ORIGEN) as c:
        c.put('/api/lab', json=lab_3pc().model_dump(mode='json'), headers=AUTH)
        assert c.post('/api/red/iniciar', headers=AUTH).status_code == 200
        reloj.ahora = VENCE + 1
        limite = time.monotonic() + 5
        while ctl.estado != 'diseño' and time.monotonic() < limite:
            time.sleep(0.05)
        assert ctl.estado == 'diseño'
        c.portal.call(app.state.vencer)          # llamarlo otra vez no falla
        assert ctl.estado == 'diseño'
