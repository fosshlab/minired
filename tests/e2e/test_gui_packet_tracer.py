"""e2e: herramientas estilo Packet Tracer en el navegador, contra un `minired gui` real (VM).

Notas, PDU simple y lista de escenario, luces de enlace (también con un "ip link set down"
hecho en la terminal), lupa (tablas MAC y ARP) y Escritorio (Configuración IP en vivo y
Navegador web). Mismas variables que test_gui_enlaces_seleccion.py.
"""

import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_gui_enlaces_seleccion import URL, caja, encuadrar, expect, nodo, pagina  # noqa: E402,F401
from test_gui_modos_trafico import cargar, detener, iniciar, ping  # noqa: E402

pytestmark = pytest.mark.skipif(not URL, reason='falta MINIRED_E2E_URL (servidor minired gui en marcha)')

from escenarios import lab_nat_acl, lab_servicios  # noqa: E402
from utiles import lab_3pc  # noqa: E402

CAPTURAS = os.environ.get('MINIRED_E2E_CAPTURAS')


def foto(pag, nombre):
    if CAPTURAS:
        pag.screenshot(path=os.path.join(CAPTURAS, nombre))


@pytest.fixture(autouse=True)
def red_detenida_al_terminar(pagina):
    yield
    pag = pagina
    if 'activa' in (pag.locator('.estado').text_content() or ''):
        detener(pag)
    pag.keyboard.press('Escape')


def herramienta(pag, nombre):
    pag.get_by_role('radio', name=nombre, exact=True).click()
    expect(pag.get_by_role('radio', name=nombre, exact=True)).to_have_attribute('aria-checked', 'true')


def luces(pag, enlace):
    return pag.locator('[data-testid="rf__edge-%s"] .luz' % enlace)


def test_notas_pdu_luces_y_lupa(pagina, tmp_path):
    pag = pagina
    cargar(pag, tmp_path, lab_3pc(('q1', 'q2', 'q3'), 'qsw'))

    # Nota: clic en el fondo, se escribe en el panel y queda en el lienzo (y en el diseño guardado).
    herramienta(pag, 'Nota')
    lienzo = caja(pag.locator('.react-flow__pane'))
    pag.mouse.click(lienzo[0] + lienzo[2] - 160, lienzo[1] + 40)
    pag.get_by_label('Texto de la nota').fill('Consigna: hacé ping de q1 a q2')
    expect(pag.locator('.nota')).to_contain_text('Consigna: hacé ping de q1 a q2')
    expect(pag.get_by_role('radio', name='Seleccionar', exact=True)).to_have_attribute('aria-checked', 'true')

    # PDU simple en diseño: queda en el escenario; un switch no puede ser extremo.
    herramienta(pag, 'PDU simple')
    expect(pag.locator('.aviso-herramienta')).to_contain_text('ORIGEN')
    nodo(pag, 'qsw').click()
    expect(pag.locator('.mensaje')).to_contain_text('es un switch')
    nodo(pag, 'q1').click()
    expect(pag.locator('.aviso-herramienta')).to_contain_text('DESTINO')
    nodo(pag, 'q2').click()
    filas = pag.locator('.lista-pdu tbody tr')
    expect(filas).to_have_count(1)
    expect(filas.first).to_contain_text('q1')
    expect(filas.first).to_contain_text('q2')
    pag.keyboard.press('Escape')
    expect(pag.get_by_role('radio', name='Seleccionar', exact=True)).to_have_attribute('aria-checked', 'true')

    # La nota y el PDU sobreviven a recargar la página (autoguardado del diseño).
    pag.reload()
    expect(pag.locator('.nota')).to_contain_text('Consigna')
    expect(pag.locator('.lista-pdu tbody tr')).to_have_count(1)
    encuadrar(pag)

    # Luces: en diseño no hay; con la red activa, verdes en los 6 extremos.
    expect(pag.locator('.luz')).to_have_count(0)
    iniciar(pag)
    expect(pag.locator('.luz-verde')).to_have_count(6, timeout=10000)
    foto(pag, '30_luces_y_escenario.png')

    # Disparar el PDU: éxito. Con el enlace de q2 bajado: fallido y luces rojas.
    pag.get_by_role('button', name='Disparar u1').click()
    expect(pag.locator('.lista-pdu .estado-pdu')).to_have_text('Éxito', timeout=15000)
    pag.locator('[data-testid="rf__edge-e2"] .arista-zona').click(force=True)
    pag.get_by_role('button', name='Bajar enlace').click()
    expect(luces(pag, 'e2').and_(pag.locator('.luz-roja'))).to_have_count(2)
    pag.get_by_role('button', name='Disparar u1').click()
    expect(pag.locator('.lista-pdu .estado-pdu')).to_have_text('Fallido', timeout=15000)
    pag.get_by_role('button', name='Subir enlace').click()
    expect(luces(pag, 'e2').and_(pag.locator('.luz-verde'))).to_have_count(2, timeout=10000)

    # Lo que se haga en la terminal también se ve: q3 apaga su interfaz.
    nodo(pag, 'q3').click()
    pag.get_by_role('button', name=re.compile('Símbolo del sistema')).click()
    filas_term = pag.locator('.terminal:visible .xterm-rows')
    expect(filas_term).to_contain_text('root@q3', timeout=10000)
    pag.locator('.terminal:visible .xterm-helper-textarea').focus()
    pag.keyboard.type('ip link set dev q3-eth0 down\n')
    expect(luces(pag, 'e3').and_(pag.locator('.luz-roja'))).to_have_count(2, timeout=10000)
    pag.keyboard.type('ip link set dev q3-eth0 up\n')
    expect(luces(pag, 'e3').and_(pag.locator('.luz-verde'))).to_have_count(2, timeout=10000)
    pag.get_by_role('button', name='Eventos', exact=False).first.click()

    # Lupa: tabla MAC del switch y tabla ARP de q1.
    herramienta(pag, 'Lupa')
    nodo(pag, 'qsw').click()
    ventana = pag.locator('.ventana-lupa')
    expect(ventana).to_contain_text('Tabla MAC')
    expect(ventana.locator('tbody')).to_contain_text('qsw-eth1')
    foto(pag, '31_lupa_tabla_mac.png')
    nodo(pag, 'q1').click()
    expect(ventana).to_contain_text('Tabla ARP')
    expect(ventana.locator('tbody')).to_contain_text('10.0.0.2')
    ventana.get_by_role('button', name='Tabla de rutas').click()
    expect(ventana.locator('tbody')).to_contain_text('10.0.0.0/24')
    ventana.get_by_role('button', name='Cerrar lupa').click()
    pag.keyboard.press('Escape')

    # Escritorio → Configuración IP: q2 pasa a 10.0.0.22 en vivo; el PDU apunta a la IP nueva.
    nodo(pag, 'q2').click()
    pag.get_by_role('button', name=re.compile('Configuración IP')).click()
    ventana = pag.get_by_role('dialog', name='Escritorio de q2')
    expect(ventana.get_by_label('Dirección IP')).to_have_value('10.0.0.2/24')
    ventana.get_by_label('Dirección IP').fill('10.0.0.22/24')
    ventana.get_by_role('button', name='Aplicar').click()
    expect(ventana.locator('pre.salida')).to_contain_text('Configuración aplicada')
    expect(ventana.get_by_label('Dirección IP')).to_have_value('10.0.0.22/24')
    foto(pag, '32_escritorio_config_ip.png')
    ventana.get_by_role('button', name='Cerrar escritorio').click()
    pag.get_by_role('button', name='Disparar u1').click()
    expect(pag.locator('.lista-pdu .estado-pdu')).to_have_text('Éxito', timeout=15000)
    expect(pag.locator('.lista-pdu tbody tr').first).to_contain_text('10.0.0.22')
    assert ' 0% packet loss' in ping(pag, 'q1', '10.0.0.22')
    detener(pag)
    # "Guardar también en el diseño": la próxima vez arranca con la IP nueva.
    nodo(pag, 'q2').click()
    expect(pag.locator('.propiedades').get_by_placeholder('10.0.0.1/24')).to_have_value('10.0.0.22/24')


def test_navegador_web(pagina, tmp_path):
    pag = pagina
    cargar(pag, tmp_path, lab_servicios())
    iniciar(pag)
    nodo(pag, 'dc1').click()
    pag.get_by_role('button', name=re.compile('Navegador web')).click()
    ventana = pag.get_by_role('dialog', name='Escritorio de dc1')
    ventana.get_by_label('Dirección').fill('web.lab')
    ventana.get_by_role('button', name='Ir').click()
    expect(ventana.locator('.estado-http')).to_contain_text('HTTP 200', timeout=15000)
    expect(ventana.frame_locator('iframe.pagina').locator('h1')).to_have_text('Hola desde da1')
    foto(pag, '33_escritorio_navegador.png')
    # dc3 está en otra LAN sin DNS: el navegador lo dice, no inventa una página.
    ventana.get_by_role('button', name='Cerrar escritorio').click()
    nodo(pag, 'dc3').click()
    pag.get_by_role('button', name=re.compile('Navegador web')).click()
    ventana = pag.get_by_role('dialog', name='Escritorio de dc3')
    ventana.get_by_label('Dirección').fill('http://web.lab/')
    ventana.get_by_role('button', name='Ir').click()
    expect(ventana.locator('.aviso')).to_contain_text('No se pudo abrir', timeout=15000)
    ventana.get_by_role('button', name='Cerrar escritorio').click()


def pdu_complejo(pag, origen, destino, protocolo, puerto=None, ttl=None):
    herramienta(pag, 'PDU complejo')
    nodo(pag, origen).click()
    nodo(pag, destino).click()
    dialogo = pag.get_by_role('dialog', name='PDU complejo')
    dialogo.get_by_role('radio', name=protocolo).check()
    if puerto is not None:
        dialogo.get_by_label('Puerto de destino').fill(str(puerto))
    if ttl is not None:
        dialogo.get_by_label('TTL').fill(str(ttl))
    return dialogo


def test_pdu_complejo_y_encender_apagar(pagina, tmp_path):
    pag = pagina
    cargar(pag, tmp_path, lab_nat_acl())
    iniciar(pag)
    filas = pag.locator('.lista-pdu tbody tr')

    # TCP 80 hacia el servidor (a través del NAT): SYN-ACK. El servidor HTTP puede tardar en arrancar.
    dialogo = pdu_complejo(pag, 'n1', 'nsrv', 'TCP', 80)
    foto(pag, '34_pdu_complejo.png')
    dialogo.get_by_role('button', name='Crear y enviar').click()
    expect(filas.first.locator('.tipo-pdu')).to_have_text('TCP 80')
    for _ in range(10):
        expect(filas.first.locator('.estado-pdu')).not_to_have_text('En curso', timeout=15000)
        if filas.first.locator('.estado-pdu').text_content() == 'Éxito':
            break
        pag.get_by_role('button', name='Disparar u1').click()
    expect(filas.first.locator('.estado-pdu')).to_have_text('Éxito')

    # TCP 22: nadie escucha, RST. Validación del diálogo: puerto fuera de rango.
    dialogo = pdu_complejo(pag, 'n1', 'nsrv', 'TCP', 70000)
    expect(dialogo.locator('.aviso')).to_contain_text('1 a 65535')
    expect(dialogo.get_by_role('button', name='Crear y enviar')).to_be_disabled()
    dialogo.get_by_label('Puerto de destino').fill('22')
    dialogo.get_by_role('button', name='Crear y enviar').click()
    expect(filas.nth(1).locator('.estado-pdu')).to_have_text('Fallido', timeout=15000)
    expect(filas.nth(1).locator('.detalle-pdu')).to_contain_text('RST')

    # ICMP con TTL 1: lo descarta el router y avisa.
    pdu_complejo(pag, 'n1', 'nsrv', 'ICMP', ttl=1).get_by_role('button', name='Crear y enviar').click()
    expect(filas.nth(2).locator('.tipo-pdu')).to_have_text('ICMP · TTL 1')
    expect(filas.nth(2).locator('.estado-pdu')).to_have_text('Fallido', timeout=15000)
    expect(filas.nth(2).locator('.detalle-pdu')).to_contain_text('10.40.0.254')
    # La ACL deniega ICMP desde n2 pero TCP pasa.
    pdu_complejo(pag, 'n2', 'nsrv', 'TCP', 80).get_by_role('button', name='Crear y enviar').click()
    expect(filas.nth(3).locator('.estado-pdu')).to_have_text('Éxito', timeout=15000)
    pag.keyboard.press('Escape')

    # Apagar el servidor: nodo gris, luces rojas en las dos puntas de su cable, el PDU falla.
    nodo(pag, 'nsrv').click()
    pag.get_by_role('button', name='Apagar equipo').click()
    expect(nodo(pag, 'nsrv').locator('.nodo.apagado')).to_have_count(1)
    expect(luces(pag, 'e4').and_(pag.locator('.luz-roja'))).to_have_count(2, timeout=10000)
    expect(pag.locator('.propiedades')).to_contain_text('Equipo apagado')
    pliegue = pag.locator('.lista-pdu-cabecera button.cerrar')
    pliegue.click()                     # la lista plegada deja ver el equipo gris
    foto(pag, '35_equipo_apagado.png')
    pliegue.click()
    pag.get_by_role('button', name='Disparar u1').click()
    expect(filas.first.locator('.estado-pdu')).to_have_text('Fallido', timeout=15000)

    # Encender: vuelve todo.
    pag.get_by_role('button', name='Encender equipo').click()
    expect(nodo(pag, 'nsrv').locator('.nodo.apagado')).to_have_count(0)
    expect(luces(pag, 'e4').and_(pag.locator('.luz-verde'))).to_have_count(2, timeout=10000)
    pag.get_by_role('button', name='Disparar u1').click()
    expect(filas.first.locator('.estado-pdu')).to_have_text('Éxito', timeout=15000)
