"""Hallazgos de la auditoría de la captura (S2 y la parte de S9 en SesionCaptura), sin root."""

import io
import os
import threading
import time

from minired.captura.capturador import Cuota
from minired.captura.pcap import escribir_pcapng, leer_archivo, leer_registros
from minired.captura.sesion_captura import SesionCaptura
from minired.modelo.a_mininet import planificar

from utiles import DATOS, RedFalsa, lab_3pc

GRABADA = os.path.join(DATOS, 'lan_3pc_ping')


def _sesion(tmp_path, clase=SesionCaptura, **kw):
    plan = planificar(lab_3pc())
    red = RedFalsa(plan, GRABADA)
    red.iniciar()
    return clase(plan, red.popen, lambda msg: None, str(tmp_path), **kw)


def _capturar(sesion, esperadas=9, timeout=5):
    sesion.iniciar()
    limite = time.monotonic() + timeout
    while len(sesion.observaciones) < esperadas and time.monotonic() < limite:
        time.sleep(0.05)
    sesion.detener()


def _pcapng_como_antes(sesion):
    """La implementación anterior (todo en memoria y sort) como referencia del formato."""
    interfaces, paquetes = [], []
    for idx, cap in enumerate(sesion.capturadores):
        ep = cap.extremo
        opuesto = sesion.plan.extremo_opuesto(ep.enlace, ep.extremo)
        interfaces.append((ep.intf, 'enlace %s: llega a %s desde %s'
                           % (ep.enlace, ep.nombre_nodo, opuesto.nombre_nodo)))
        if not os.path.exists(cap.ruta):
            continue
        archivo = os.path.basename(cap.ruta)
        for reg in leer_archivo(cap.ruta):
            obs = sesion._por_registro.get((archivo, reg.n))
            comentario = 'minired %s %s %s' % (obs.id, obs.paquete, obs.confianza) if obs else None
            paquetes.append((idx, reg.ts_ns, reg.largo_original, reg.datos, comentario))
    paquetes.sort(key=lambda p: p[1])
    f = io.BytesIO()
    escribir_pcapng(f, interfaces, paquetes)
    return f.getvalue(), len(paquetes)


def test_pcapng_en_streaming_igual_al_de_antes(tmp_path):
    sesion = _sesion(tmp_path)
    try:
        _capturar(sesion)
        assert len(sesion.observaciones) == 9
        f = io.BytesIO()
        n = sesion.escribir_pcapng(f)
        esperado, n_esperado = _pcapng_como_antes(sesion)
        assert (f.getvalue(), n) == (esperado, n_esperado)
        assert f.getvalue().count(b'minired o') == 9
        assert sesion.estado()['limite_alcanzado'] is False
    finally:
        sesion.descartar()


def test_lectura_incremental_igual_a_la_completa():
    for nombre in os.listdir(GRABADA):
        if nombre.endswith('.pcap'):
            ruta = os.path.join(GRABADA, nombre)
            completos = [(r.n, r.ts_ns, r.datos) for r in leer_archivo(ruta)]
            de_a_poco = [(r.n, r.ts_ns, r.datos) for r in leer_registros(ruta, trozo=7)]
            assert completos == de_a_poco


class SesionChica(SesionCaptura):
    MAX_BYTES = 400


def test_tope_de_captura(tmp_path):
    """S2: al llegar al tope se deja de guardar; los archivos quedan como PCAP válidos (solo
    registros completos) y estado() lo avisa."""
    sesion = _sesion(tmp_path, SesionChica)
    try:
        _capturar(sesion, timeout=2)
        estado = sesion.estado()
        assert estado['limite_alcanzado'] is True
        assert estado['limite_bytes'] == 400
        assert 0 < estado['bytes_guardados'] <= 400
        assert any(c['limite_alcanzado'] for c in estado['capturadores'])
        en_disco = 0
        for cap in sesion.capturadores:
            if not os.path.exists(cap.ruta):
                continue
            tam = os.path.getsize(cap.ruta)
            en_disco += tam
            if tam:
                regs = leer_archivo(cap.ruta)
                assert tam == 24 + sum(16 + len(r.datos) for r in regs), cap.ruta
        assert en_disco == estado['bytes_guardados']
        # Cada observación apunta a un registro que está en su archivo.
        for obs in sesion.observaciones:
            ruta = os.path.join(sesion.directorio, obs.pcap_archivo)
            assert obs.pcap_n <= len(leer_archivo(ruta))
        assert len(sesion.observaciones) < 9
        f = io.BytesIO()
        assert sesion.escribir_pcapng(f) == sum(len(leer_archivo(c.ruta)) for c in sesion.capturadores
                                                if os.path.exists(c.ruta) and os.path.getsize(c.ruta))
    finally:
        sesion.descartar()


def test_cuota_compartida():
    c = Cuota(100)
    assert c.reservar(60) and not c.reservar(50)
    assert c.alcanzada
    assert not c.reservar(1)       # una vez alcanzada, nadie más guarda: el corte es parejo
    assert Cuota().reservar(10 ** 12)


def test_activar_enlace_y_detener_no_dejan_tcpdump_huerfano(tmp_path):
    """S9: un enlace que se sube mientras se detiene la captura no deja un tcpdump vivo."""
    sesion = _sesion(tmp_path, en_espera={'e1'})
    arrancar = sesion._arrancar
    empezo = threading.Event()

    def arrancar_lento(capturadores, timeout):
        empezo.set()
        time.sleep(0.3)               # mientras tanto se pide detener
        arrancar(capturadores, timeout)

    sesion._arrancar = arrancar_lento
    try:
        sesion.iniciar()
        empezo.clear()
        activar = threading.Thread(target=sesion.activar_enlace, args=('e1',))
        activar.start()
        assert empezo.wait(5)
        detener = threading.Thread(target=sesion.detener)
        detener.start()
        activar.join(10)
        detener.join(10)
        assert not sesion.activa
        procesos = [c.proceso for c in sesion.capturadores if c.proceso is not None]
        assert len(procesos) == len(sesion.capturadores)
        assert all(p.poll() is not None for p in procesos), 'quedó un tcpdump vivo'
        # Con la captura detenida, subir el enlace ya no arranca nada.
        sesion.en_espera.add('e2')
        sesion.activar_enlace('e2')
        assert 'e2' in sesion.en_espera
    finally:
        sesion.descartar()
