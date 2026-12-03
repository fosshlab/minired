"""Idiomas del backend: catálogos completos y coherentes, y el idioma de cada pedido."""

import asyncio
import contextvars
import re

import pytest
from fastapi.testclient import TestClient

from minired import i18n
from minired.captura.interpretar import Interprete
from minired.idiomas import en, pt
from minired.runtime.controlador import Controlador
from minired.runtime.worker import Worker
from minired.servidor.app import crear_app
from minired.servidor.seguridad import Config

from i18n_extraer import textos
from utiles import RedFalsa, escenario_grabado

TOKEN = 'secreto-i18n'
AUTH = {'Authorization': 'Bearer ' + TOKEN}
MARCAS = re.compile(r'%[sd]|\{[a-z]+\}')


@pytest.fixture(autouse=True)
def castellano_al_terminar():
    yield
    i18n.fijar_por_defecto('es')


@pytest.mark.parametrize('catalogo', [en.TEXTOS, pt.TEXTOS], ids=['en', 'pt'])
def test_catalogo_completo_y_sin_sobrantes(catalogo):
    marcados = textos()
    faltan = {k: v for k, v in marcados.items() if k not in catalogo}
    assert not faltan, 'sin traducir: %s' % faltan
    sobran = set(catalogo) - set(marcados)
    assert not sobran, 'el código ya no usa: %s' % sobran


@pytest.mark.parametrize('catalogo', [en.TEXTOS, pt.TEXTOS], ids=['en', 'pt'])
def test_traducciones_conservan_los_marcadores(catalogo):
    for original, traduccion in catalogo.items():
        assert MARCAS.findall(original) == MARCAS.findall(traduccion), (original, traduccion)
        assert traduccion.strip(), original


def test_normalizar_y_respaldo_en_castellano():
    assert i18n.normalizar('en-US') == 'en' and i18n.normalizar('pt_BR.UTF-8') == 'pt'
    assert i18n.normalizar('fr') is None and i18n.normalizar(None) is None

    def en_contexto(codigo, texto):
        i18n.fijar(codigo)
        return i18n.t(texto)
    assert contextvars.copy_context().run(en_contexto, 'en', 'nodo inexistente') == 'nonexistent node'
    assert contextvars.copy_context().run(en_contexto, 'pt', 'nodo inexistente') == 'nó inexistente'
    assert contextvars.copy_context().run(en_contexto, 'en', 'texto sin catálogo') == 'texto sin catálogo'


def test_worker_usa_el_idioma_del_pedido():
    w = Worker('prueba-i18n')
    try:
        async def pedido(codigo):
            i18n.fijar(codigo)
            return await w.run(lambda: i18n.t('la red no está activa'))
        assert contextvars.copy_context().run(asyncio.run, pedido('pt')) == 'a rede não está ativa'
        assert contextvars.copy_context().run(asyncio.run, pedido('en')) == 'the network is not running'
    finally:
        w.cerrar(2)


def test_api_responde_en_el_idioma_pedido(tmp_path):
    ctl = Controlador(RedFalsa, directorio_capturas=str(tmp_path))
    with TestClient(crear_app(ctl, Config(puerto=8787, token=TOKEN)), base_url='http://127.0.0.1:8787') as c:
        r = c.post('/api/red/detener', headers={**AUTH, 'X-Idioma': 'en'})
        assert r.status_code == 409 and r.json()['detalle'] == 'the network is not running'
        r = c.post('/api/red/detener', headers={**AUTH, 'X-Idioma': 'pt'})
        assert r.json()['detalle'] == 'a rede não está ativa'
        malo = {'nodos': [{'id': 'a', 'nombre': 'a', 'tipo': 'pc', 'x': 0, 'y': 0,
                           'interfaces': [{'puerto': 0, 'ip': '10.0.0.1'}]}], 'enlaces': []}
        r = c.post('/api/lab/validar', json=malo, headers={**AUTH, 'X-Idioma': 'en'})
        assert any('the network prefix is missing' in e for e in r.json()['errores']), r.json()
        r = c.post('/api/red/detener', headers={**AUTH, 'X-Idioma': 'es'})
        assert r.json()['detalle'] == 'la red no está activa'


def test_vista_osi_en_ingles_y_portugues():
    plan, obs, estado = escenario_grabado('lan_3pc')
    arp = next(o for o in obs if o.nodo == 'sw' and 'arp' in o.resumen)

    def visita(codigo):
        i18n.fijar(codigo)
        return Interprete(plan, obs, estado).visita(arp.id)
    v = contextvars.copy_context().run(visita, 'en')
    assert any('Learns the source MAC' in d['texto'] for d in v['decisiones']), v['decisiones']
    assert v['entrada'][-1]['nombre'] == 'Port'
    v = contextvars.copy_context().run(visita, 'pt')
    assert any('Aprende o MAC de origem' in d['texto'] for d in v['decisiones']), v['decisiones']
