"""Vista OSI: ACL de entrada hacia el propio router, emparejamiento de respuestas y ACL exterior con NAT."""

from minired.captura.correlador import Observacion
from minired.captura.decodificar import decodificar
from minired.captura.interpretar import CONFIGURACION, INFERIDO, OBSERVADO, Interprete
from minired.modelo.a_mininet import planificar
from minired.modelo.topologia import Lab

import tramas as T
from escenarios import lab_nat_acl
from utiles import lab_3pc

MS = 1_000_000


class Obs:
    """Arma observaciones sintéticas con la relación padre/hijo ya resuelta (sin correlador)."""

    def __init__(self, plan):
        self.plan = plan
        self.lista = []

    def __call__(self, ms, intf, datos, padre=None):
        ep = self.plan.por_intf[intf]
        opuesto = self.plan.extremo_opuesto(ep.enlace, ep.extremo)
        o = Observacion(len(self.lista) + 1, ms * MS, ep.enlace, ep.extremo, ep.nodo, opuesto.nodo, intf,
                        datos, len(datos), intf + '.pcap', len(self.lista) + 1, decodificar(datos))
        o.paquete = 'p%d' % o.seq
        o.confianza = 'alta'
        if padre is not None:
            o.padre, o.profundidad, o.paquete = padre.id, padre.profundidad + 1, padre.paquete
        self.lista.append(o)
        return o


def eco(plan, src_intf, dst_intf, src, dst, ident, seq=1, tipo=8, ttl=64):
    return T.eth(plan.macs[dst_intf], plan.macs[src_intf], 0x0800,
                 T.ipv4(src, dst, 1, T.icmp_eco(ident=ident, seq=seq, tipo=tipo), ttl=ttl))


def textos(v):
    return [(d['fuente'], d['texto']) for d in v['decisiones']]


def tiene(v, fuente, fragmento):
    assert any(f == fuente and fragmento in t for f, t in textos(v)), (fragmento, textos(v))


# --- C2: la ACL de entrada también corre en el gancho input -------------------

def test_ping_a_la_interfaz_del_router_denegado_por_la_acl():
    plan = planificar(lab_nat_acl())
    o = Obs(plan)
    # n2 (denegado para ICMP) y n1 (permitido) hacen ping a la IP interior del router.
    n2 = o(0, 'nr-eth0', eco(plan, 'n2-eth0', 'nr-eth0', '10.40.0.2', '10.40.0.254', ident=11))
    n1 = o(10, 'nr-eth0', eco(plan, 'n1-eth0', 'nr-eth0', '10.40.0.1', '10.40.0.254', ident=12))
    rta = o(11, 'ns-eth3', eco(plan, 'nr-eth0', 'ns-eth3', '10.40.0.254', '10.40.0.1', ident=12, tipo=0))
    it = Interprete(plan, o.lista)

    v = it.visita(n2.id)
    assert v['resultado'] == 'descartado'
    tiene(v, OBSERVADO, 'La IP destino 10.40.0.254 es suya')
    tiene(v, CONFIGURACION, 'coincide con la regla 1 (denegar icmp desde 10.40.0.2/32): descarta')
    tiene(v, CONFIGURACION, 'gancho input de nftables')
    assert not any('Solicitud de eco para él' in t for _, t in textos(v))

    v = it.visita(n1.id)
    assert v['resultado'] == 'respondido'
    tiene(v, CONFIGURACION, 'permite el paquete por la regla 2 (permitir ip)')
    tiene(v, OBSERVADO, 'responde con una respuesta de eco (paquete %s)' % rta.paquete)


# --- C3: respuestas de eco por identificador, secuencia y par de IP -----------

def test_dos_pc_con_el_mismo_seq_cada_solicitud_con_su_respuesta():
    plan = planificar(lab_3pc())
    o = Obs(plan)
    # xa1 y xa3 hacen ping a xa2 con seq=1; xa2 responde primero a xa3.
    de1 = o(0, 'xa2-eth0', eco(plan, 'xs1-eth2', 'xa2-eth0', '10.0.0.1', '10.0.0.2', ident=100))
    de3 = o(1, 'xa2-eth0', eco(plan, 'xs1-eth2', 'xa2-eth0', '10.0.0.3', '10.0.0.2', ident=200))
    a3 = o(2, 'xs1-eth2', eco(plan, 'xa2-eth0', 'xs1-eth2', '10.0.0.2', '10.0.0.3', ident=200, tipo=0))
    a1 = o(3, 'xs1-eth2', eco(plan, 'xa2-eth0', 'xs1-eth2', '10.0.0.2', '10.0.0.1', ident=100, tipo=0))
    it = Interprete(plan, o.lista)

    tiene(it.visita(de1.id), OBSERVADO, '(paquete %s)' % a1.paquete)
    tiene(it.visita(de3.id), OBSERVADO, '(paquete %s)' % a3.paquete)
    tiene(it.visita(a1.id)['origen'], OBSERVADO, 'solicitud de eco que recibió (paquete %s)' % de1.paquete)
    tiene(it.visita(a3.id)['origen'], OBSERVADO, 'solicitud de eco que recibió (paquete %s)' % de3.paquete)


def test_mismo_ident_y_seq_pero_otro_par_de_ip_no_es_la_respuesta():
    plan = planificar(lab_3pc())
    o = Obs(plan)
    de1 = o(0, 'xa2-eth0', eco(plan, 'xs1-eth2', 'xa2-eth0', '10.0.0.1', '10.0.0.2', ident=7))
    o(1, 'xs1-eth2', eco(plan, 'xa2-eth0', 'xs1-eth2', '10.0.0.2', '10.0.0.3', ident=7, tipo=0))
    v = Interprete(plan, o.lista).visita(de1.id)
    assert v['resultado'] == 'entregado'
    tiene(v, OBSERVADO, 'no se observó la respuesta')


def test_respuesta_arp_por_el_par_de_ip():
    plan = planificar(lab_3pc())
    o = Obs(plan)

    def arp(op, sha, spa, tpa, dst):
        carga = bytes([0, 1, 8, 0, 6, 4, 0, op]) + T.mac(sha) + bytes(int(x) for x in spa.split('.')) \
            + b'\0' * 6 + bytes(int(x) for x in tpa.split('.'))
        return T.eth(dst, sha, 0x0806, carga)

    m2 = plan.macs['xa2-eth0']
    pide1 = o(0, 'xa2-eth0', arp(1, plan.macs['xa1-eth0'], '10.0.0.1', '10.0.0.2', 'ff:ff:ff:ff:ff:ff'))
    # Una respuesta de xa2 a OTRA pregunta (de xa3) no es la respuesta a xa1.
    o(1, 'xs1-eth2', arp(2, m2, '10.0.0.2', '10.0.0.3', plan.macs['xa3-eth0']))
    v = Interprete(plan, o.lista).visita(pide1.id)
    assert v['resultado'] == 'entregado'
    tiene(v, OBSERVADO, 'no se observó la respuesta')


# --- C4: ACL en la interfaz exterior con NAT ---------------------------------

def lab_acl_exterior():
    """Como nat_acl, pero con una ACL de entrada en la interfaz EXTERIOR que filtra por destino interior."""
    lab = lab_nat_acl().model_dump(mode='json', exclude_none=True)
    r = next(n for n in lab['nodos'] if n['id'] == 'r')
    r['interfaces'][1]['acl_entrada'] = [{'accion': 'permitir', 'protocolo': 'ip', 'destino': '10.40.0.1/32'}]
    return Lab.model_validate(lab)


def test_acl_exterior_evalua_el_destino_des_traducido():
    plan = planificar(lab_acl_exterior())
    o = Obs(plan)
    ida1 = o(0, 'nr-eth0', eco(plan, 'n1-eth0', 'nr-eth0', '10.40.0.1', '203.0.113.10', ident=21))
    o(1, 'nsrv-eth0', eco(plan, 'nr-eth1', 'nsrv-eth0', '203.0.113.1', '203.0.113.10', ident=21, ttl=63), ida1)
    vuelta1 = o(2, 'nr-eth1', eco(plan, 'nsrv-eth0', 'nr-eth1', '203.0.113.10', '203.0.113.1', ident=21, tipo=0))
    o(3, 'ns-eth3', eco(plan, 'nr-eth0', 'ns-eth3', '203.0.113.10', '10.40.0.1', ident=21, tipo=0, ttl=63), vuelta1)
    # n2: la respuesta no está permitida por la ACL exterior y no sale (nftables la descarta en forward).
    ida2 = o(10, 'nr-eth0', eco(plan, 'n2-eth0', 'nr-eth0', '10.40.0.2', '203.0.113.10', ident=22))
    o(11, 'nsrv-eth0', eco(plan, 'nr-eth1', 'nsrv-eth0', '203.0.113.1', '203.0.113.10', ident=4022, ttl=63), ida2)
    vuelta2 = o(12, 'nr-eth1', eco(plan, 'nsrv-eth0', 'nr-eth1', '203.0.113.10', '203.0.113.1', ident=4022, tipo=0))
    it = Interprete(plan, o.lista)

    v = it.visita(vuelta1.id)
    assert v['resultado'] == 'traducido'
    tiene(v, INFERIDO, 'la ACL de entrada evalúa el destino 10.40.0.1, no 203.0.113.1')
    tiene(v, CONFIGURACION, 'permite el paquete por la regla 1 (permitir ip hacia 10.40.0.1/32)')

    v = it.visita(vuelta2.id)
    assert v['resultado'] == 'descartado'
    tiene(v, OBSERVADO, 'responde a la conexión que el NAT tradujo en el paquete %s' % ida2.paquete)
    tiene(v, INFERIDO, 'evalúa el destino 10.40.0.2, no 203.0.113.1')
    tiene(v, CONFIGURACION, 'el "deny any" implícito lo descarta')
    assert not any('Solicitud de eco para él' in t for _, t in textos(v))


def test_ping_desde_afuera_a_la_ip_publica_es_para_el_router():
    plan = planificar(lab_acl_exterior())
    o = Obs(plan)
    eco_ext = o(0, 'nr-eth1', eco(plan, 'nsrv-eth0', 'nr-eth1', '203.0.113.10', '203.0.113.1', ident=5))
    v = Interprete(plan, o.lista).visita(eco_ext.id)
    # Sin conexión NAT previa va al gancho input: la ACL exterior (solo hacia 10.40.0.1) lo descarta.
    assert v['resultado'] == 'descartado'
    tiene(v, OBSERVADO, 'La IP destino 203.0.113.1 es suya: el paquete es para el router')
    tiene(v, CONFIGURACION, 'gancho input de nftables')
