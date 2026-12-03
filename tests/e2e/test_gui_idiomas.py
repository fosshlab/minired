"""e2e: la interfaz en inglés y en portugués, contra un `minired gui` real (VM).

Un navegador en inglés abre la GUI en inglés; la vista OSI explica las decisiones en inglés
(las genera el servidor, que recibe el idioma en cada pedido). El selector cambia a portugués, recarga y conserva el laboratorio.
"""

import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_gui_enlaces_seleccion import URL, encuadrar, expect, nodo, sync_api  # noqa: E402
from test_gui_modos_trafico import cargar  # noqa: E402

pytestmark = pytest.mark.skipif(not URL, reason='falta MINIRED_E2E_URL (servidor minired gui en marcha)')

from utiles import lab_3pc  # noqa: E402

CAPTURAS = os.environ.get('MINIRED_E2E_CAPTURAS')


@pytest.fixture
def pagina_en():
    with sync_api.sync_playwright() as p:
        chrome = os.environ.get('MINIRED_E2E_CHROME')
        nav = p.chromium.launch(headless=True, **({'executable_path': chrome} if chrome else {}))
        pag = nav.new_page(viewport={'width': 1440, 'height': 1200}, locale='en-US')
        errores = []
        pag.on('pageerror', lambda e: errores.append(str(e)))
        pag.goto(URL)
        yield pag
        estado = pag.locator('.estado').text_content() or ''
        if re.search('running|ativa', estado):
            pag.locator('header button', has_text=re.compile('Stop network|Parar rede')).click()
            expect(pag.locator('.estado')).to_contain_text(re.compile('design|projeto'), timeout=40000)
        pag.evaluate("localStorage.removeItem('minired.idioma')")
        assert errores == [], errores
        nav.close()


def foto(pag, nombre):
    if CAPTURAS:
        pag.screenshot(path=os.path.join(CAPTURAS, nombre))


def test_ingles_y_portugues(pagina_en, tmp_path):
    pag = pagina_en
    expect(pag.locator('.estado')).to_have_text('Network: design', timeout=10000)
    expect(pag.get_by_role('button', name='New', exact=True)).to_be_visible()
    expect(pag.locator('.paleta')).to_contain_text('Devices')
    cargar(pag, tmp_path, lab_3pc(('q1', 'q2', 'q3'), 'qsw'))

    pag.get_by_role('button', name='▶ Start network').click()
    expect(pag.locator('.estado')).to_have_text('Network: running', timeout=40000)
    sim = pag.locator('header button', has_text='Simulation')
    sim.click()
    expect(sim).to_contain_text('capturing', timeout=15000)
    nodo(pag, 'q1').click()
    pag.get_by_placeholder('Destination IP').fill('10.0.0.2')
    pag.get_by_role('button', name='ping -c 1').click()
    expect(pag.get_by_role('button', name='ping -c 1')).to_be_enabled(timeout=20000)
    expect(pag.locator('.lista-eventos thead')).to_contain_text('Last device')
    fila = pag.locator('.lista-eventos.simple tbody tr').filter(has_text='ARP: who has 10.0.0.2? (asks q1)').filter(
        has=pag.locator('td:nth-child(4)', has_text=re.compile('^qsw$')))
    expect(fila.first).to_be_visible(timeout=15000)
    fila.first.click()
    panel = pag.locator('.panel-osi')
    expect(panel.locator('.decisiones')).to_contain_text('Learns the source MAC', timeout=10000)
    expect(panel.locator('.decisiones')).to_contain_text('The destination MAC is broadcast')
    expect(panel.locator('.resultado')).to_have_text('Floods')
    expect(panel).to_contain_text('OSI Model')
    foto(pag, '36_interfaz_en_ingles.png')
    panel.get_by_role('button', name='Close details').click()

    # Portugués: recarga, el laboratorio sigue (autoguardado) y la red sigue activa en el servidor.
    pag.get_by_label('Language').select_option('pt')
    expect(pag.locator('.estado')).to_have_text('Rede: ativa', timeout=15000)
    expect(pag.get_by_role('button', name='■ Parar rede')).to_be_visible()
    expect(pag.locator('.react-flow__node')).to_have_count(4)
    encuadrar(pag)
    nodo(pag, 'q2').click()
    expect(pag.get_by_role('button', name='Desligar equipamento')).to_be_visible()
    pag.get_by_role('button', name='Desligar equipamento').click()
    expect(pag.locator('.lateral')).to_contain_text('Equipamento desligado')
    pag.get_by_role('button', name='Ligar equipamento').click()
    expect(pag.get_by_role('button', name='Desligar equipamento')).to_be_visible(timeout=10000)
    foto(pag, '37_interfaz_en_portugues.png')
    assert pag.evaluate("document.documentElement.lang") == 'pt'
