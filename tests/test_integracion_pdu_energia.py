"""Integración con root (VM): PDU complejo y encender/apagar equipos sobre una red real.

PDU complejo: TCP (SYN-ACK / RST), UDP (respuesta DNS / ICMP puerto inalcanzable) e ICMP con
TTL agotado en el router, todo atravesando NAT. Energía: apagar un servidor y un switch pone
rojas las luces de los dos extremos de cada cable, el PDU falla y, al encender, vuelve a andar
con la tabla ARP / MAC vacía; un enlace bajado a mano sigue bajado aunque se encienda el equipo.
"""

import os
import shutil
import time

import pytest

pytestmark = pytest.mark.root

if os.geteuid() != 0 or not shutil.which('mnexec'):
    pytest.skip('requiere root y Mininet', allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

from minired.runtime.controlador import Controlador  # noqa: E402
from minired.runtime.edunet import RedMininet  # noqa: E402
from minired.servidor.app import crear_app  # noqa: E402
from minired.servidor.seguridad import Config  # noqa: E402

from escenarios import lab_nat_acl, lab_servicios  # noqa: E402

TOKEN = 'token-pdu'
AUTH = {'Authorization': 'Bearer ' + TOKEN}


def esperar(fn, segundos=15):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        v = fn()
        if v:
            return v
        time.sleep(0.3)
    return fn()


@pytest.fixture
def red(tmp_path):
    ctl = Controlador(RedMininet, directorio_capturas=str(tmp_path))
    app = crear_app(ctl, Config(puerto=8787, token=TOKEN))
    with TestClient(app, base_url='http://127.0.0.1:8787') as c:
        def arrancar(lab):
            assert c.put('/api/lab', json=lab.model_dump(mode='json'), headers=AUTH).status_code == 200
            assert c.post('/api/red/iniciar', headers=AUTH).status_code == 200
        yield c, ctl, arrancar
        if ctl.estado == 'activa':
            assert c.post('/api/red/detener', headers=AUTH).status_code == 200


def disparar(c, origen, destino, **opciones):
    r = c.post('/api/pdus/disparar', json={'origen': origen, 'destino': destino, **opciones}, headers=AUTH)
    assert r.status_code == 200, r.text
    return r.json()


def test_pdu_complejo_tcp_udp_y_ttl(red):
    c, _, arrancar = red
    arrancar(lab_nat_acl())
    assert disparar(c, 'n1', 'web')['exito']                      # el ping de siempre

    # SYN → SYN-ACK a través del NAT (se espera a que el servidor HTTP termine de arrancar).
    r = esperar(lambda: (lambda x: x if x['exito'] else None)(disparar(c, 'n1', 'web', protocolo='tcp', puerto=80)), 10)
    assert r and r['resultado'] == 'aceptada', r
    r = disparar(c, 'n1', 'web', protocolo='tcp', puerto=22)
    assert not r['exito'] and r['resultado'] == 'rechazada' and 'RST' in r['detalle'], r
    r = disparar(c, 'n1', 'web', protocolo='udp', puerto=9)
    assert not r['exito'] and r['resultado'] == 'rechazada' and 'puerto inalcanzable' in r['detalle'], r

    # TTL=1: el router (primer salto) lo descarta y avisa; el detalle dice quién.
    r = disparar(c, 'n1', 'web', ttl=1)
    assert not r['exito'] and r['resultado'] == 'ttl_excedido' and '10.40.0.254' in r['detalle'], r
    r = disparar(c, 'n1', 'web', protocolo='udp', puerto=9, ttl=1)
    assert r['resultado'] == 'ttl_excedido' and '10.40.0.254' in r['detalle'], r
    r = disparar(c, 'n1', 'web', protocolo='tcp', puerto=80, ttl=1)
    assert not r['exito'] and r['resultado'] in ('ttl_excedido', 'inalcanzable'), r
    assert disparar(c, 'n1', 'web', ttl=2, tamano=1000, cantidad=2)['exito']

    # La ACL deniega ICMP desde n2, pero deja pasar TCP: el PDU complejo lo muestra.
    assert not disparar(c, 'n2', 'web')['exito']
    assert disparar(c, 'n2', 'web', protocolo='tcp', puerto=80)['exito']


def test_pdu_udp_dns_y_encender_apagar(red):
    c, ctl, arrancar = red
    arrancar(lab_servicios())
    esperar(lambda: c.get('/api/nodos/ca/ipconfig', headers=AUTH).json()['ip'])

    r = disparar(c, 'ca', 'srva', protocolo='udp', puerto=53)
    assert r['exito'] and r['resultado'] == 'respuesta', r          # dnsmasq contesta la consulta
    assert disparar(c, 'ca', 'srva')['exito']

    def luces():
        return c.get('/api/enlaces/estado', headers=AUTH).json()

    # Apagar el servidor: rojas en los dos extremos de su cable, el PDU hacia él falla,
    # no abre Escritorio y un PDU desde él no sale.
    estado = c.post('/api/nodos/srva/energia', json={'encendido': False}, headers=AUTH).json()
    assert estado['apagados'] == ['srva']
    l = esperar(lambda: (lambda x: x if not x['dsa-eth1']['arriba'] else None)(luces()), 5)
    assert not l['da1-eth0']['arriba'] and not l['dsa-eth1']['arriba'] and l['dc1-eth0']['arriba']
    assert not disparar(c, 'ca', 'srva')['exito']
    assert c.get('/api/nodos/srva/ipconfig', headers=AUTH).status_code == 409
    assert disparar(c, 'srva', 'ca')['resultado'] == 'origen_apagado'

    # Con el equipo apagado se baja y se sube su cable: el cable vuelve, el equipo no.
    assert c.post('/api/enlaces/e1/estado', json={'arriba': False}, headers=AUTH).status_code == 200
    assert c.post('/api/enlaces/e1/estado', json={'arriba': True}, headers=AUTH).status_code == 200
    assert not luces()['da1-eth0']['arriba']

    # Encender: vuelve todo, con la tabla ARP vacía (recién prendido) y la ruta por defecto repuesta.
    assert c.post('/api/nodos/srva/energia', json={'encendido': True}, headers=AUTH).json()['apagados'] == []
    assert esperar(lambda: luces()['da1-eth0']['arriba'] and luces()['dsa-eth1']['arriba'], 5)
    arp = c.get('/api/nodos/srva/tablas', headers=AUTH).json()['arp']
    assert not [f for f in arp if f.get('estado') not in ('FAILED', 'INCOMPLETE')], arp
    assert esperar(lambda: disparar(c, 'ca', 'srva')['exito'], 10)

    # Un enlace bajado a mano sigue bajado aunque el equipo se apague y se encienda.
    assert c.post('/api/enlaces/e2/estado', json={'arriba': False}, headers=AUTH).status_code == 200
    c.post('/api/nodos/ca/energia', json={'encendido': False}, headers=AUTH)
    c.post('/api/nodos/ca/energia', json={'encendido': True}, headers=AUTH)
    assert not luces()['dc1-eth0']['arriba']
    assert c.post('/api/enlaces/e2/estado', json={'arriba': True}, headers=AUTH).status_code == 200
    assert esperar(lambda: luces()['dc1-eth0']['arriba'], 5)

    # Apagar el switch: caen sus tres cables (las dos puntas); al encender, tabla MAC vacía.
    c.post('/api/nodos/sa/energia', json={'encendido': False}, headers=AUTH)
    l = esperar(lambda: (lambda x: x if not x['dc1-eth0']['arriba'] else None)(luces()), 5)
    assert not any(l[i]['arriba'] for i in ('dsa-eth1', 'dsa-eth2', 'dsa-eth3', 'da1-eth0', 'dc1-eth0', 'dc2-eth0'))
    assert l['dsb-eth1']['arriba']
    assert not disparar(c, 'ca', 'srva')['exito']
    c.post('/api/nodos/sa/energia', json={'encendido': True}, headers=AUTH)
    assert c.get('/api/nodos/sa/tablas', headers=AUTH).json()['mac'] == []
    assert esperar(lambda: disparar(c, 'ca', 'srva')['exito'], 10)
    # La terminal de un equipo apagado no abre.
    c.post('/api/nodos/cb/energia', json={'encendido': False}, headers=AUTH)
    with pytest.raises(Exception):
        import asyncio
        asyncio.run(ctl.abrir_terminal('cb'))
