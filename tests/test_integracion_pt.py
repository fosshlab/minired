"""Integración con root (VM): funciones estilo Packet Tracer sobre una red real.

PDU simple (con destino por DHCP), luces de enlace con el estado real de Linux, Escritorio
(configuración IP en vivo y navegador web) y lupa (tablas ARP, MAC y rutas).
"""

import ipaddress
import os
import shutil
import subprocess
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

from escenarios import lab_servicios  # noqa: E402

TOKEN = 'token-pt'
AUTH = {'Authorization': 'Bearer ' + TOKEN}


def esperar(fn, segundos=15):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        v = fn()
        if v:
            return v
        time.sleep(0.3)
    return fn()


def test_funciones_estilo_packet_tracer(tmp_path):
    lab = lab_servicios()
    ctl = Controlador(RedMininet, directorio_capturas=str(tmp_path))
    app = crear_app(ctl, Config(puerto=8787, token=TOKEN))
    with TestClient(app, base_url='http://127.0.0.1:8787') as c:
        datos = lab.model_dump(mode='json')
        datos['pdus'] = [{'id': 'u1', 'origen': 'srva', 'destino': 'ca'}]
        assert c.put('/api/lab', json=datos, headers=AUTH).status_code == 200
        assert c.post('/api/red/iniciar', headers=AUTH).status_code == 200

        def ip_actual(nodo):
            return c.get('/api/nodos/%s/ipconfig' % nodo, headers=AUTH).json()['ip']
        ip_dc1 = esperar(lambda: ip_actual('ca'))
        assert ipaddress.ip_interface(ip_dc1).ip in ipaddress.ip_network('10.30.0.0/24')

        # PDU simple hacia una PC con DHCP: la IP del destino se resuelve en vivo.
        r = c.post('/api/pdus/disparar', json={'origen': 'srva', 'destino': 'ca'}, headers=AUTH).json()
        assert r['exito'] and r['ip'] == ip_dc1.split('/')[0], r

        # Luces de enlace: estado real. Bajar por la API apaga los dos extremos; un
        # "ip link set down" hecho a mano en la terminal también se ve.
        luces = c.get('/api/enlaces/estado', headers=AUTH).json()
        assert all(v['arriba'] for v in luces.values()) and len(luces) == 10
        assert c.post('/api/enlaces/e2/estado', json={'arriba': False}, headers=AUTH).status_code == 200
        luces = c.get('/api/enlaces/estado', headers=AUTH).json()
        assert not luces['dc1-eth0']['arriba'] and not luces['dsa-eth2']['arriba']
        assert c.post('/api/enlaces/e2/estado', json={'arriba': True}, headers=AUTH).status_code == 200
        p = ctl.red.popen('ca2', ['ip', 'link', 'set', 'dev', 'dc2-eth0', 'down'])
        p.wait(5)
        luces = esperar(lambda: (lambda l: l if not l['dsa-eth3']['arriba'] else None)(
            c.get('/api/enlaces/estado', headers=AUTH).json()), 5)
        assert not luces['dc2-eth0']['arriba'] and not luces['dsa-eth3']['arriba']
        assert luces['dc1-eth0']['arriba']
        ctl.red.popen('ca2', ['ip', 'link', 'set', 'dev', 'dc2-eth0', 'up']).wait(5)

        # Escritorio → Configuración IP: pasar dc2 a estática y volver a DHCP, en vivo.
        r = c.post('/api/nodos/ca2/ipconfig', json={'modo': 'estatica', 'ip': '10.30.0.77/24',
                                                     'gateway': '10.30.0.254', 'dns': '10.30.0.1'}, headers=AUTH)
        assert r.status_code == 200, r.text
        cfg = c.get('/api/nodos/ca2/ipconfig', headers=AUTH).json()
        assert (cfg['ip'], cfg['gateway'], cfg['dns']) == ('10.30.0.77/24', '10.30.0.254', '10.30.0.1')
        assert c.post('/api/pdus/disparar', json={'origen': 'ca2', 'destino': 'srva'}, headers=AUTH).json()['exito']
        # El PDU apunta a la IP que el equipo tiene ahora, no a la del diseño.
        r = c.post('/api/pdus/disparar', json={'origen': 'srva', 'destino': 'ca2'}, headers=AUTH).json()
        assert r['exito'] and r['ip'] == '10.30.0.77', r
        r = c.post('/api/nodos/ca2/ipconfig', json={'modo': 'dhcp'}, headers=AUTH).json()
        assert r['codigo'] == 0 and 'recibió' in r['salida'], r
        assert ipaddress.ip_interface(ip_actual('ca2')).ip in ipaddress.ip_network('10.30.0.0/24')
        assert ip_actual('ca2') != '10.30.0.77/24'

        # Escritorio → Navegador web: la página se pide DESDE la PC (resuelve por el DNS del lab).
        r = c.post('/api/nodos/ca/navegar', json={'url': 'http://web.lab/'}, headers=AUTH).json()
        assert r['http'] == 200 and 'Hola desde da1' in r['cuerpo'] and 'text/html' in r['tipo'], r
        r = c.post('/api/nodos/cb/navegar', json={'url': 'http://web.lab/'}, headers=AUTH).json()
        assert r['http'] == 0 and r['codigo'] != 0 and r['error']                 # dc3 no tiene DNS

        # Lupa: tablas MAC, ARP y rutas.
        mac = c.get('/api/nodos/sa/tablas', headers=AUTH).json()['mac']
        assert {'intf': 'dsa-eth1', 'mac': '02:00:00:00:03:00'} in [{'intf': f['intf'], 'mac': f['mac']} for f in mac]
        t = c.get('/api/nodos/ca/tablas', headers=AUTH).json()
        assert any(a['ip'] == '10.30.0.1' and a['mac'] == '02:00:00:00:03:00' for a in t['arp']), t
        assert {'destino': '0.0.0.0/0', 'via': '10.30.0.254', 'intf': 'dc1-eth0', 'origen': 'configurada'} in t['rutas']
        assert c.post('/api/red/detener', headers=AUTH).json()['estado'] == 'diseño'
    assert not [i for i in os.listdir('/sys/class/net') if i.startswith(('dc1', 'dc2', 'dc3', 'da1', 'db1', 'dsa', 'dsb'))]
