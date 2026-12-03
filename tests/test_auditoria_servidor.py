"""Hallazgos de la auditoría del servidor (S1, S6, S7, S8, S9, S10), sin root."""

import asyncio
import json
import os
import pty
import stat
import subprocess
import threading
import time

import pytest
from fastapi.testclient import TestClient

from minired import i18n
from minired.__main__ import escribir_token
from minired.runtime import controlador as modulo_controlador
from minired.runtime.controlador import Conflicto, Controlador, Terminal
from minired.servidor.app import MAX_CUERPO, MAX_ENTRADA_PTY, _puente_pty, crear_app
from minired.servidor.seguridad import Config

from utiles import DATOS, RedFalsa, lab_3pc

TOKEN = 'secreto-auditoria'
BASE = 'http://127.0.0.1:8787'
AUTH = {'Authorization': 'Bearer ' + TOKEN, 'X-Idioma': 'es'}


@pytest.fixture(autouse=True)
def castellano_al_terminar():
    yield
    i18n.fijar_por_defecto('es')


@pytest.fixture
def cliente(tmp_path):
    ctl = Controlador(lambda plan: RedFalsa(plan, os.path.join(DATOS, 'lan_3pc_ping')),
                      directorio_capturas=str(tmp_path))
    with TestClient(crear_app(ctl, Config(puerto=8787, token=TOKEN)), base_url=BASE) as c:
        yield c


def lab_json():
    return lab_3pc().model_dump(mode='json')


# --- S1 y S10: puente PTY ------------------------------------------------------

class WSFalso:
    """Lo mínimo de un WebSocket de Starlette para _puente_pty."""

    def __init__(self, mensajes):
        self.entrantes = asyncio.Queue()
        for m in mensajes:
            self.entrantes.put_nowait(m)
        self.enviados = []
        self.cierre = None
        self.leidos = 0

    async def receive(self):
        msg = await self.entrantes.get()
        self.leidos += 1
        return msg

    async def send_bytes(self, datos):
        self.enviados.append(datos)

    async def close(self, codigo=1000, razon=None):
        self.cierre = (codigo, razon)
        self.entrantes.put_nowait({'type': 'websocket.disconnect'})


class ControladorFalso:
    def __init__(self):
        self.cerradas = []

    async def cerrar_terminal(self, terminal):
        self.cerradas.append(terminal)
        await terminal.cerrar()


def terminal_que_no_lee():
    """Un PTY con un proceso que nunca lee stdin: el búfer de entrada del tty se llena enseguida."""
    maestro, esclavo = pty.openpty()
    try:
        proceso = subprocess.Popen(['sleep', '30'], stdin=esclavo, stdout=esclavo, stderr=esclavo,
                                   start_new_session=True)
    finally:
        os.close(esclavo)
    return Terminal(proceso, maestro)


def test_terminal_deja_el_fd_no_bloqueante():
    terminal = terminal_que_no_lee()
    try:
        assert os.get_blocking(terminal.maestro) is False
    finally:
        asyncio.run(terminal.cerrar())
    assert terminal.proceso.poll() is not None


def test_pegar_mucho_en_una_terminal_que_no_lee_no_congela_el_loop():
    """S1: antes os.write se bloqueaba a los ~9 KB en el hilo del loop y se congelaba todo."""
    async def escenario():
        terminal = terminal_que_no_lee()
        trozo = b'x' * 1023 + b'\n'
        mensajes = [{'type': 'websocket.receive', 'bytes': trozo * 64} for _ in range(20)]   # 1,25 MiB
        ws = WSFalso(mensajes)
        ctl = ControladorFalso()
        latidos = 0
        fin = asyncio.Event()

        async def latir():
            nonlocal latidos
            while not fin.is_set():
                latidos += 1
                await asyncio.sleep(0.005)

        corazon = asyncio.create_task(latir())
        puente = asyncio.create_task(_puente_pty(ws, ctl, terminal))
        limite = time.monotonic() + 5
        while ws.leidos < len(mensajes) and time.monotonic() < limite:
            await asyncio.sleep(0.01)
        antes = latidos
        await asyncio.sleep(0.1)
        assert latidos > antes, 'el event loop quedó bloqueado'
        assert ws.leidos == len(mensajes), 'el puente dejó de leer el WebSocket'
        avisos = [d for d in ws.enviados if b'minired:' in d]
        assert len(avisos) == 1, ws.enviados       # un solo aviso por tanda descartada
        await ws.entrantes.put({'type': 'websocket.disconnect'})
        await asyncio.wait_for(puente, 10)
        fin.set()
        await corazon
        assert ctl.cerradas == [terminal] and terminal.cerrada
        assert terminal.proceso.poll() is not None
        return latidos

    assert asyncio.run(escenario()) > 0


def test_entrada_que_cabe_llega_al_proceso():
    async def escenario():
        maestro, esclavo = pty.openpty()
        try:
            proceso = subprocess.Popen(['cat'], stdin=esclavo, stdout=esclavo, stderr=esclavo,
                                       start_new_session=True)
        finally:
            os.close(esclavo)
        terminal = Terminal(proceso, maestro)
        ws = WSFalso([{'type': 'websocket.receive', 'bytes': b'hola minired\n'}])
        puente = asyncio.create_task(_puente_pty(ws, ControladorFalso(), terminal))
        limite = time.monotonic() + 5
        while b'hola minired' not in b''.join(ws.enviados) and time.monotonic() < limite:
            await asyncio.sleep(0.01)
        await ws.entrantes.put({'type': 'websocket.disconnect'})
        await asyncio.wait_for(puente, 10)
        return b''.join(ws.enviados)

    assert b'hola minired' in asyncio.run(escenario())
    assert MAX_ENTRADA_PTY >= 4096


def test_cerrar_la_terminal_saca_el_fd_del_loop_antes_de_cerrarlo(monkeypatch):
    """S10: al detener la red el fd se cerraba con el lector todavía registrado en el loop."""
    async def escenario():
        loop = asyncio.get_running_loop()
        terminal = terminal_que_no_lee()
        fd = terminal.maestro
        registrado_al_cerrar = []
        cerrar_real = os.close

        def cerrar_espiado(n):
            if n == fd:
                # remove_* devuelve True si el fd seguía registrado
                registrado_al_cerrar.append((loop.remove_reader(n), loop.remove_writer(n)))
            cerrar_real(n)

        monkeypatch.setattr(modulo_controlador.os, 'close', cerrar_espiado)
        # Una escritura pendiente deja también registrado el escritor.
        ws = WSFalso([{'type': 'websocket.receive', 'bytes': b'y' * 30000}])
        puente = asyncio.create_task(_puente_pty(ws, ControladorFalso(), terminal))
        while ws.leidos < 1:
            await asyncio.sleep(0.01)
        await terminal.cerrar()                       # lo que hace Controlador.detener()
        await asyncio.wait_for(puente, 10)
        return registrado_al_cerrar, ws.cierre, terminal

    registrado, cierre, terminal = asyncio.run(escenario())
    assert registrado == [(False, False)]
    assert cierre is not None and cierre[0] == 1000
    assert terminal.proceso.poll() is not None


def test_terminal_websocket_se_cierra_al_detener_la_red(cliente):
    assert cliente.put('/api/lab', json=lab_json(), headers=AUTH).status_code == 200
    assert cliente.post('/api/red/iniciar', headers=AUTH).status_code == 200
    with cliente.websocket_connect('ws://127.0.0.1:8787/ws/terminal/pc1', headers={'origin': BASE},
                                   subprotocols=['minired', 'token.' + TOKEN]) as ws:
        ws.send_bytes(b'echo listo\n')
        salida = b''
        limite = time.monotonic() + 5
        while b'listo' not in salida and time.monotonic() < limite:
            salida += ws.receive_bytes()
        assert cliente.post('/api/red/detener', headers=AUTH).json()['estado'] == 'diseño'
        msg = ws.receive()
        while msg['type'] == 'websocket.send':
            msg = ws.receive()
        assert msg['type'] == 'websocket.close' and msg['code'] == 1000
    assert cliente.app.state.controlador.terminales == set()


# --- S6: --token-archivo -------------------------------------------------------

def test_token_reemplaza_archivo_previo_con_permisos_0600(tmp_path):
    ruta = tmp_path / 'token'
    ruta.write_text('viejo')
    os.chmod(ruta, 0o644)
    escribir_token(str(ruta), 'nuevo')
    assert ruta.read_text() == 'nuevo'
    assert stat.S_IMODE(os.lstat(ruta).st_mode) == 0o600


def test_token_no_sigue_enlaces_simbolicos(tmp_path):
    destino = tmp_path / 'ajeno'
    destino.write_text('no tocar')
    enlace = tmp_path / 'token'
    enlace.symlink_to(destino)
    escribir_token(str(enlace), 'secreto')
    assert destino.read_text() == 'no tocar'
    assert not os.path.islink(enlace) and enlace.read_text() == 'secreto'
    assert stat.S_IMODE(os.lstat(enlace).st_mode) == 0o600


# --- S7: cuerpo grande o muy anidado --------------------------------------------

def test_cuerpo_demasiado_grande_413(cliente):
    cuerpo = b'{"nodos": [], "x": "' + b'a' * MAX_CUERPO + b'"}'
    r = cliente.put('/api/lab', content=cuerpo, headers={**AUTH, 'Content-Type': 'application/json'})
    assert r.status_code == 413
    assert r.json()['detalle'] == 'el pedido es demasiado grande'
    r = cliente.put('/api/lab', content=cuerpo, headers={**AUTH, 'X-Idioma': 'en'})
    assert r.status_code == 413 and r.json()['detalle'] == 'the request is too large'


def test_cuerpo_sin_content_length_tambien_se_corta(cliente):
    def trozos():
        for _ in range(MAX_CUERPO // 65536 + 2):
            yield b' ' * 65536
    r = cliente.put('/api/lab', content=trozos(), headers=AUTH)
    assert r.status_code == 413


def test_json_muy_anidado_400(cliente):
    r = cliente.put('/api/lab', content=b'[' * 100000 + b']' * 100000, headers=AUTH)
    assert r.status_code == 400
    assert r.json()['detail'] == 'el JSON tiene demasiados niveles de anidamiento'
    assert cliente.get('/api/lab', headers=AUTH).status_code == 200


# --- S8: coordenadas -----------------------------------------------------------

@pytest.mark.parametrize('valor', ['NaN', 'Infinity', '-Infinity', '1e999', '2e6', '-2e6'])
@pytest.mark.parametrize('donde', ['nodo', 'nota'])
def test_coordenadas_invalidas_rechazadas(cliente, valor, donde):
    lab = lab_json()
    if donde == 'nodo':
        lab['nodos'][1]['x'] = '@@'
    else:
        lab['notas'] = [{'id': 'n1', 'x': 0, 'y': '@@', 'texto': 'consigna'}]
    cuerpo = json.dumps(lab).replace('"@@"', valor)
    r = cliente.put('/api/lab', content=cuerpo, headers=AUTH)
    assert r.status_code == 422, r.text
    assert cliente.get('/api/lab', headers=AUTH).status_code == 200


def test_coordenadas_validas_aceptadas(cliente):
    lab = lab_json()
    lab['nodos'][1]['x'] = -1e6
    lab['nodos'][1]['y'] = 123.5
    assert cliente.put('/api/lab', json=lab, headers=AUTH).status_code == 200
    assert cliente.get('/api/lab', headers=AUTH).json()['nodos'][1]['x'] == -1e6


# --- S9: detener en medio de una operación ---------------------------------------

class RedLenta(RedFalsa):
    """ip_de y enlace se quedan esperando hasta que la prueba los suelta."""

    def __init__(self, plan, directorio):
        super().__init__(plan, directorio)
        self.entro = threading.Event()
        self.seguir = threading.Event()

    def ip_de(self, nodo_id):
        self.entro.set()
        self.seguir.wait(5)
        return super().ip_de(nodo_id)

    def enlace(self, enlace_id, arriba, apagados=()):
        self.entro.set()
        self.seguir.wait(5)
        return super().enlace(enlace_id, arriba, apagados)


def _con_red_lenta(prueba):
    async def escenario():
        ctl = Controlador(lambda plan: RedLenta(plan, os.path.join(DATOS, 'lan_3pc_ping')))
        ctl.conectar_bus(asyncio.get_running_loop())
        try:
            await ctl.guardar_lab(lab_3pc())
            await ctl.iniciar()
            return await prueba(ctl, ctl.red)
        finally:
            ctl.worker.cerrar(5)
    return asyncio.run(escenario())


def test_disparar_pdu_mientras_se_detiene_da_conflicto():
    async def prueba(ctl, red):
        tarea = asyncio.create_task(ctl.disparar_pdu('pc1', 'pc2'))
        assert await asyncio.to_thread(red.entro.wait, 5)
        await ctl.detener()
        red.seguir.set()
        with pytest.raises(Conflicto):
            await tarea
        assert not getattr(red, 'pdus', [])
    _con_red_lenta(prueba)


def test_enlace_mientras_se_detiene_da_conflicto():
    async def prueba(ctl, red):
        tarea = asyncio.create_task(ctl.enlace('e1', True))
        assert await asyncio.to_thread(red.entro.wait, 5)
        deteniendo = asyncio.create_task(ctl.detener())
        await asyncio.sleep(0.05)
        red.seguir.set()
        with pytest.raises(Conflicto):
            await tarea
        await deteniendo
        assert ctl.estado == 'diseño'
    _con_red_lenta(prueba)
