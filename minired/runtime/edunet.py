"""Red Mininet construida desde un PlanRed. Todos sus métodos corren en el hilo del Worker.

Nunca se arma texto de shell con valores del usuario: los comandos se pasan
como lista de argumentos y los valores ya vienen validados por el modelo.
"""

import fcntl
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import time

from ..modelo.topologia import HOSTS, TipoNodo, nombre_intf, nombre_subintf
from . import servicios as sv
from .procesos import inodo_netns, matar_netns
from ..i18n import N_, t


# Sonda del PDU complejo TCP/UDP. Corre DENTRO del namespace del origen con `python3 -I -c`;
# imprime una palabra (y, si la hay, la IP de quien avisó con ICMP). Con IP_RECVERR el kernel
# entrega los ICMP de error (TTL agotado, puerto o destino inalcanzable) que provoca el PDU.
SONDA = r"""
import errno, socket, struct, sys
proto, ip, puerto, ttl = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM if proto == 'tcp' else socket.SOCK_DGRAM)
if ttl:
    s.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, ttl)
s.setsockopt(socket.IPPROTO_IP, 11, 1)  # IP_RECVERR
s.settimeout(3)
def fin(r):
    print(r)
    sys.exit(0)
def icmp():
    try:
        _, anc, _, _ = s.recvmsg(512, 512, socket.MSG_ERRQUEUE | socket.MSG_DONTWAIT)
    except OSError:
        return None
    for nivel, tipo, datos in anc:
        if nivel == socket.IPPROTO_IP and tipo == 11 and len(datos) >= 24:
            _, origen, t, c = struct.unpack('=IBBB', datos[:7])
            quien = socket.inet_ntoa(datos[20:24])
            if origen == 2 and t == 11:
                return 'ttl_excedido ' + quien
            if origen == 2 and t == 3 and c == 3:
                return 'rechazada ' + quien
            if origen == 2 and t == 3:
                return 'inalcanzable ' + quien
    return None
try:
    s.connect((ip, puerto))
    if proto == 'tcp':
        fin('aceptada')
    if puerto == 53:  # una consulta DNS de verdad, para que el servidor conteste
        datos = bytes.fromhex('123401000001000000000000') + b'\x07minired\x03lab\x00\x00\x01\x00\x01'
    else:
        datos = b'minired PDU\n'
    s.send(datos)
    s.recv(2048)
    fin('respuesta')
except socket.timeout:
    fin(icmp() or 'sin_respuesta')
except ConnectionRefusedError:
    fin(icmp() or 'rechazada')
except OSError as e:
    fin(icmp() or {errno.EHOSTUNREACH: 'inalcanzable', errno.ENETUNREACH: 'sin_ruta'}.get(e.errno, 'error'))
"""

DETALLE_SONDA = {
    'aceptada': N_('SYN → SYN-ACK: hay un servicio escuchando en ese puerto y aceptó la conexión.'),
    'respuesta': N_('El servicio UDP contestó el datagrama.'),
    'rechazada': None,  # depende del protocolo: ver detalle_sonda()
    'sin_respuesta': None,
    'ttl_excedido': N_('TTL agotado en el camino: el router {quien} descartó el paquete y avisó con ICMP "Time exceeded".'),
    'inalcanzable': N_('Destino inalcanzable{de}: sin ruta, o nadie respondió al ARP.'),
    'sin_ruta': N_('El origen no tiene ruta hacia esa red (falta el gateway o una ruta).'),
    'error': N_('No se pudo enviar el PDU.'),
}


def detalle_sonda(protocolo, linea):
    """('tcp', 'ttl_excedido 10.0.1.1') -> ('ttl_excedido', texto para el estudiante)."""
    partes = (linea or 'error').split()
    resultado, quien = partes[0], (partes[1] if len(partes) > 1 else '')
    if resultado not in DETALLE_SONDA:
        resultado = 'error'
    if resultado == 'rechazada':
        texto = (t('SYN → RST: el equipo existe pero nada escucha en ese puerto (o una ACL lo rechazó).')
                 if protocolo == 'tcp' else
                 t('ICMP "puerto inalcanzable": el equipo existe pero nada escucha en ese puerto UDP.'))
    elif resultado == 'sin_respuesta':
        texto = (t('Sin respuesta al SYN: el paquete se perdió o un filtro (ACL con drop) lo descartó.')
                 if protocolo == 'tcp' else
                 t('Sin respuesta: en UDP puede ser un servicio que no contesta, o un filtro que descarta.'))
    else:
        texto = t(DETALLE_SONDA[resultado]).format(quien=quien or '?', de=t(' (avisó %s)') % quien if quien else '')
    return resultado, texto


class ErrorRed(Exception):
    pass


def _comunicar(p, timeout, argv=None):
    """communicate() con tiempo límite que no deja procesos vivos: si vence, mata el proceso,
    lo espera (sin zombis) y avisa con ErrorRed, que la API ya sabe responder."""
    try:
        return p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        nombre = ' '.join(map(str, argv if argv is not None else p.args))
        raise ErrorRed(t('%s no terminó en %d s y se canceló') % (nombre, int(timeout))) from None


# --- rutas que Linux borra al bajar una interfaz ---------------------------

def _es_ruta_manual(r):
    """Ruta de `ip -j -4 route` puesta a mano o por el script de udhcpc: sin "protocol" (proto
    boot, que iproute2 no muestra), sin "scope" (las conectadas son scope link), con gateway y
    de un solo salto. Las de FRR (proto static/ospf) las repone zebra; las conectadas, el kernel."""
    return (isinstance(r, dict) and 'protocol' not in r and 'scope' not in r
            and bool(r.get('dst')) and bool(r.get('gateway'))
            and r.get('type', 'unicast') == 'unicast')


def _sale_por(r, intfs):
    # Al bajar la interfaz física también caen sus subinterfaces VLAN (eth0.10).
    dev = r.get('dev') or ''
    return any(dev == i or dev.startswith(i + '.') for i in intfs)


def argv_ruta(r):
    """Argumentos de `ip route replace` para reponer la ruta: solo destino, gateway, interfaz,
    métrica y onlink. Las marcas de estado (linkdown, dead) no se copian: `ip route` las rechaza."""
    argv = [r['dst'], 'via', r['gateway']]
    if r.get('dev'):
        argv += ['dev', r['dev']]
    if r.get('metric') is not None:
        argv += ['metric', str(int(r['metric']))]
    if 'onlink' in (r.get('flags') or ()):
        argv.append('onlink')
    return tuple(argv)


def rutas_manuales(rutas, intfs=None):
    """{(destino, métrica): argv} de las rutas manuales que salen por `intfs` (todas si es None).
    La clave es la identidad de la ruta en el kernel: dos fotos del mismo destino se pisan."""
    return {(r['dst'], int(r.get('metric') or 0)): argv_ruta(r) for r in rutas
            if _es_ruta_manual(r) and (intfs is None or _sale_por(r, intfs))}


# --- lectura acotada de la salida de un proceso ----------------------------

MARCA_CURL = '@minired-http '


def leer_acotado(p, maximo, plazo):
    """Lee el stdout de `p` hasta `maximo` + 1 bytes, hasta EOF o hasta que venza `plazo`, sin
    juntar más en memoria. Devuelve (datos[:maximo], truncado); el proceso puede seguir vivo."""
    fd = p.stdout.fileno()
    partes, total = [], 0
    limite = time.monotonic() + plazo
    while total <= maximo:
        resta = limite - time.monotonic()
        if resta <= 0:
            break
        listos, _, _ = select.select([fd], [], [], resta)
        if not listos:
            continue
        trozo = os.read(fd, min(65536, maximo + 1 - total))
        if not trozo:
            break
        partes.append(trozo)
        total += len(trozo)
    datos = b''.join(partes)
    return datos[:maximo], len(datos) > maximo


def separar_marca_curl(err):
    """Separa del stderr de curl la línea del -w (código HTTP y tipo) de los mensajes de error."""
    codigo, tipo, resto = 0, '', []
    for linea in err.decode(errors='replace').splitlines():
        if linea.startswith(MARCA_CURL):
            partes = linea[len(MARCA_CURL):].split(' ', 1)
            codigo = int(partes[0]) if partes[0].isdigit() else 0
            tipo = partes[1] if len(partes) > 1 else ''
        elif linea.strip():
            resto.append(linea)
    return codigo, tipo, '\n'.join(resto).strip()


def _clase_router():
    """Router Linux: un Node en su namespace con reenvío IPv4 (no depende de nodelib.LinuxRouter,
    que no está en todas las versiones instaladas del fork)."""
    from mininet.node import Node

    class RouterLinux(Node):
        def config(self, **params):
            r = super().config(**params)
            self.cmd('sysctl -qw net.ipv4.ip_forward=1')
            return r

    return RouterLinux


class RedMininet:
    def __init__(self, plan):
        self.plan = plan
        self.net = None
        self._nodos = {}            # id -> nodo Mininet
        self._netns = {}            # id -> inodo del namespace de red (nodos con namespace)
        self._rutas_guardadas = {}  # id -> {(destino, métrica): argv} a reponer al subir un enlace
        self._procesos = []         # servicios lanzados (FRR, dnsmasq, HTTP, udhcpc)
        self.directorio = None      # archivos privados de los nodos (frr.conf, leases, logs)

    # --- ciclo de vida -----------------------------------------------------

    def iniciar(self):
        from mininet.log import setLogLevel
        from mininet.net import Mininet
        from mininet.node import OVSBridge

        setLogLevel('warning')
        self._verificar_nombres_libres()
        lab = self.plan.lab
        net = Mininet(topo=None, switch=OVSBridge, controller=None, build=False,
                      autoSetMacs=False, autoStaticArp=False, waitConnected=False)
        self.net = net
        try:
            for nodo in lab.nodos:
                if nodo.tipo in HOSTS:
                    n = net.addHost(nodo.nombre, ip=None)
                elif nodo.tipo == TipoNodo.router:
                    n = net.addHost(nodo.nombre, cls=_clase_router(), ip=None)
                else:
                    n = net.addSwitch(nodo.nombre, cls=OVSBridge, dpid=self.plan.dpids[nodo.id])
                self._nodos[nodo.id] = n
            for enlace in lab.enlaces:
                a, b = self.plan.enlaces[enlace.id]
                net.addLink(self._nodos[a.nodo], self._nodos[b.nodo],
                            port1=enlace.a.puerto, port2=enlace.b.puerto,
                            intfName1=a.intf, intfName2=b.intf,
                            addr1=self.plan.macs[a.intf], addr2=self.plan.macs[b.intf])
            net.build()
            net.start()
            for nodo_id, n in self._nodos.items():
                if getattr(n, 'inNamespace', False):
                    self._netns[nodo_id] = inodo_netns(n.pid)
            self.directorio = tempfile.mkdtemp(prefix='minired-red-')      # 0700, solo root
            self._configurar()
            self._servicios()
            for enlace in lab.enlaces:
                if enlace.desconectado:
                    self.enlace(enlace.id, False)
        except Exception:
            self.detener()
            raise

    def _verificar_nombres_libres(self):
        """No pisar otra red: si ya existe una interfaz o un bridge con nuestros nombres, no se inicia."""
        existentes = set(os.listdir('/sys/class/net'))
        ocupados = sorted(existentes & (set(self.plan.por_intf) |
                                        {n.nombre for n in self.plan.lab.nodos
                                         if n.tipo == TipoNodo.switch}))
        if ocupados:
            raise ErrorRed(t('ya existen en el sistema: %s (¿hay otra red Mininet en marcha?)')
                           % ', '.join(ocupados))

    def _configurar(self):
        ethtool = shutil.which('ethtool')
        for nodo in self.plan.lab.nodos:
            n = self._nodos[nodo.id]
            if nodo.tipo != TipoNodo.switch:
                for clave in ('all', 'default', 'lo'):
                    self._ejecutar(n, ['sysctl', '-qw', 'net.ipv6.conf.%s.disable_ipv6=1' % clave])
        for ep in self.plan.por_intf.values():
            n = self._nodos[ep.nodo]
            # Sin IPv6 (evita ruido de ND/MLD en la simulación) y sin offloads (checksums reales).
            self._ejecutar(n, ['sysctl', '-qw', 'net.ipv6.conf.%s.disable_ipv6=1' % ep.intf])
            if ethtool:
                self._ejecutar(n, [ethtool, '-K', ep.intf, 'tx', 'off', 'rx', 'off'], tolerar=True)
            if ep.ip and ep.tipo != TipoNodo.switch:
                self._ejecutar(n, ['ip', 'addr', 'flush', 'dev', ep.intf])
                self._ejecutar(n, ['ip', 'addr', 'add', ep.ip, 'dev', ep.intf])
            self._ejecutar(n, ['ip', 'link', 'set', 'dev', ep.intf, 'up'])
        for nodo in self.plan.lab.nodos:
            n = self._nodos[nodo.id]
            if nodo.tipo == TipoNodo.switch:
                self._vlan_switch(nodo, n)
            if nodo.tipo == TipoNodo.router:
                self._subinterfaces(nodo, n, ethtool)
                if not nodo.frr:
                    for ruta in nodo.rutas:
                        self._ejecutar(n, ['ip', 'route', 'replace', str(ruta.destino), 'via', str(ruta.via)])
            if nodo.gateway is not None:
                self._ejecutar(n, ['ip', 'route', 'replace', 'default', 'via', str(nodo.gateway)])

    def _vlan_switch(self, nodo, n):
        for intf in nodo.interfaces:
            puerto = nombre_intf(nodo, intf.puerto)
            if puerto not in self.plan.por_intf:
                continue            # puerto configurado pero sin enlace
            if intf.vlan is not None:
                self._ejecutar(n, ['ovs-vsctl', 'set', 'port', puerto, 'tag=%d' % intf.vlan,
                                   'vlan_mode=access'])
            elif intf.troncal is not None:
                self._ejecutar(n, ['ovs-vsctl', 'set', 'port', puerto,
                                   'trunks=%s' % ','.join(str(v) for v in intf.troncal),
                                   'vlan_mode=trunk'])

    def _subinterfaces(self, nodo, n, ethtool):
        for intf in nodo.interfaces:
            base = nombre_intf(nodo, intf.puerto)
            for sub in intf.subinterfaces:
                nombre = nombre_subintf(nodo, intf.puerto, sub.vlan)
                self._ejecutar(n, ['ip', 'link', 'add', 'link', base, 'name', nombre,
                                   'type', 'vlan', 'id', str(sub.vlan)])
                self._ejecutar(n, ['sysctl', '-qw', 'net/ipv6/conf/%s/disable_ipv6=1' % nombre])
                if ethtool:
                    self._ejecutar(n, [ethtool, '-K', nombre, 'tx', 'off', 'rx', 'off'], tolerar=True)
                self._ejecutar(n, ['ip', 'addr', 'add', str(sub.ip), 'dev', nombre])
                self._ejecutar(n, ['ip', 'link', 'set', 'dev', nombre, 'up'])

    # --- servicios por nodo (etapa 3) --------------------------------------

    def _dir_nodo(self, nodo, sub=''):
        d = os.path.join(self.directorio, nodo.nombre, sub) if sub else os.path.join(self.directorio, nodo.nombre)
        os.makedirs(d, mode=0o700, exist_ok=True)
        return d

    def _lanzar(self, n, argv, log, env=None):
        with open(log, 'ab') as salida:
            p = n.popen(argv, stdin=subprocess.DEVNULL, stdout=salida, stderr=subprocess.STDOUT,
                        **({'env': env} if env else {}))
        self._procesos.append(p)
        return p

    def _servicios(self):
        lab = self.plan.lab
        guion = os.path.join(self.directorio, 'udhcpc.sh')
        bin_dir = os.path.join(self.directorio, 'bin')
        os.makedirs(bin_dir, mode=0o755)
        os.chmod(self.directorio, 0o711)       # que FRR/dnsmasq (sin root) lleguen a su carpeta
        for ruta, texto in ((guion, sv.UDHCPC_SCRIPT), (os.path.join(bin_dir, 'renovar-dhcp'), sv.RENOVAR_DHCP)):
            with open(ruta, 'w') as f:
                f.write(texto)
            os.chmod(ruta, 0o755)
        # resolv.conf privado en cada nodo con namespace: el DNS del sistema no se filtra al lab.
        for nodo in lab.nodos:
            if nodo.id not in self._netns:
                continue
            resolv = os.path.join(self._dir_nodo(nodo), 'resolv.conf')
            with open(resolv, 'w') as f:
                if nodo.dns is not None:
                    f.write('nameserver %s\n' % nodo.dns)
            destino = os.path.realpath('/etc/resolv.conf')     # suele ser un enlace simbólico
            if os.path.isfile(destino):
                self._ejecutar(self._nodos[nodo.id], ['mount', '--bind', resolv, destino])
        for nodo in lab.nodos:
            n = self._nodos[nodo.id]
            if nodo.tipo == TipoNodo.router:
                if nodo.frr:
                    self._iniciar_frr(nodo, n)
                if sv.necesita_nft(nodo):
                    ruta = os.path.join(self._dir_nodo(nodo), 'minired.nft')
                    with open(ruta, 'w') as f:
                        f.write(sv.nft_ruleset(nodo))
                    self._ejecutar(n, ['nft', '-f', ruta])
            elif nodo.tipo == TipoNodo.servidor and nodo.servicios is not None:
                self._iniciar_servidor(nodo, n)
        # Las PC con DHCP piden su IP cuando los servidores ya escuchan.
        for nodo in lab.nodos:
            if nodo.dhcp:
                self._lanzar(self._nodos[nodo.id], self._argv_dhcp(nodo),
                             os.path.join(self._dir_nodo(nodo), 'dhcp.log'),
                             env=dict(os.environ, **self._entorno_dhcp(nodo)))

    def _argv_dhcp(self, nodo):
        return sv.argv_udhcpc(nombre_intf(nodo, 0), self.directorio)

    def _entorno_dhcp(self, nodo):
        return {'MINIRED_RESOLV': os.path.join(self.directorio, nodo.nombre, 'resolv.conf'),
                'MINIRED_DIR': self.directorio, 'MINIRED_INTF': nombre_intf(nodo, 0)}

    def _iniciar_frr(self, nodo, n):
        if not (os.path.exists(sv.FRR_DIR + '/zebra') and os.path.isdir('/run/frr')):
            raise ErrorRed(t('%s usa FRR, pero FRRouting no está instalado (apt install frr)') % nodo.nombre)
        etc = self._dir_nodo(nodo, 'etc-frr')
        run = self._dir_nodo(nodo, 'run-frr')
        import grp
        import pwd
        uid, gid = pwd.getpwnam('frr').pw_uid, grp.getgrnam('frr').gr_gid
        with open(os.path.join(etc, 'frr.conf'), 'w') as f:
            f.write(sv.frr_conf(nodo, self.plan.lab))
        open(os.path.join(etc, 'vtysh.conf'), 'w').close()
        for d in (etc, run):
            os.chown(d, uid, gid)
            os.chmod(d, 0o770)
        for nombre in os.listdir(etc):
            os.chown(os.path.join(etc, nombre), uid, gid)
            os.chmod(os.path.join(etc, nombre), 0o660)
        # Carpetas privadas montadas en el namespace del router: vtysh, sockets y PID no se
        # mezclan con el FRR del sistema ni con el de otro router.
        self._ejecutar(n, ['mount', '--bind', etc, '/etc/frr'])
        self._ejecutar(n, ['mount', '--bind', run, '/run/frr'])
        log = os.path.join(self._dir_nodo(nodo), 'frr.salida')
        for daemon in sv.daemons_frr(nodo):
            self._lanzar(n, sv.argv_frr(daemon), log)
            vty = os.path.join(run, '%s.vty' % daemon)
            limite = time.monotonic() + 10
            while not os.path.exists(vty):
                if time.monotonic() > limite or self._procesos[-1].poll() is not None:
                    raise ErrorRed(t('FRR (%s) no arrancó en %s: %s') % (daemon, nodo.nombre, _cola(log)))
                time.sleep(0.05)

    def _iniciar_servidor(self, nodo, n):
        d = self._dir_nodo(nodo)
        intf = nombre_intf(nodo, 0)
        if sv.necesita_dnsmasq(nodo):
            os.chmod(d, 0o755)          # dnsmasq escribe su log después de dejar root
            p = self._lanzar(n, sv.argv_dnsmasq(nodo, intf, d), os.path.join(d, 'dnsmasq.salida'))
            limite = time.monotonic() + 5
            while not os.path.exists(os.path.join(d, 'dnsmasq.pid')):
                if time.monotonic() > limite or p.poll() is not None:
                    raise ErrorRed(t('dnsmasq no arrancó en %s: %s')
                                   % (nodo.nombre, _cola(os.path.join(d, 'dnsmasq.salida'))))
                time.sleep(0.05)
        if nodo.servicios.http:
            www = self._dir_nodo(nodo, 'www')
            with open(os.path.join(www, 'index.html'), 'w') as f:
                f.write(sv.pagina_http(nodo))
            ip = next(i.ip.ip for i in nodo.interfaces if i.ip is not None)
            self._lanzar(n, sv.argv_http(ip, www), os.path.join(d, 'http.log'))

    def _ejecutar(self, n, argv, tolerar=False):
        p = n.popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, err = _comunicar(p, 20, argv)
        if p.returncode != 0 and not tolerar:
            raise ErrorRed(t('%s en %s falló: %s') % (' '.join(argv), n.name,
                                                   err.decode(errors='replace').strip()))
        return out.decode(errors='replace')

    def detener(self):
        net, self.net = self.net, None
        nodos, self._nodos = self._nodos, {}
        netns, self._netns = self._netns, {}
        shells = {n.pid for n in nodos.values() if getattr(n, 'pid', None)}
        # Primero los servicios (sin tocar las shells que Mininet usa para limpiar)...
        matar_netns(netns.values(), excepto=shells)
        try:
            if net is not None:
                net.stop()
        finally:
            # ...y después cualquier resto que mantenga vivo un namespace.
            matar_netns(netns.values())
            for p in self._procesos:
                try:
                    p.wait(1)
                except Exception:
                    pass
            self._procesos = []
            if self.directorio:
                shutil.rmtree(self.directorio, ignore_errors=True)
                self.directorio = None

    # --- acceso a nodos ----------------------------------------------------

    def nodo(self, nodo_id):
        try:
            return self._nodos[nodo_id]
        except KeyError:
            raise ErrorRed(t('nodo inexistente o red detenida: %s') % nodo_id) from None

    def tiene_namespace(self, nodo_id):
        return bool(getattr(self.nodo(nodo_id), 'inNamespace', False))

    def popen(self, nodo_id, argv, **kwargs):
        """Proceso dentro del namespace del nodo (los switches viven en el namespace raíz)."""
        return self.nodo(nodo_id).popen(argv, **kwargs)

    def popen_terminal(self, nodo_id, esclavo):
        """bash interactivo con el PTY `esclavo` como terminal de control, dentro del namespace."""
        n = self.nodo(nodo_id)
        if not getattr(n, 'inNamespace', False):
            raise ErrorRed(t('%s no tiene namespace propio: no se abre terminal') % n.name)
        entorno = {'TERM': 'xterm-256color', 'LANG': 'C.UTF-8', 'HOME': '/root',
                   'PATH': '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',
                   'PS1': 'root@%s:\\w# ' % n.name}
        nodo = self.plan.lab.nodo(nodo_id)
        if self.directorio:
            entorno['PATH'] = os.path.join(self.directorio, 'bin') + ':' + entorno['PATH']
            if nodo.tipo in HOSTS:
                entorno.update(self._entorno_dhcp(nodo))

        def tty_de_control():
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)

        return subprocess.Popen(['mnexec', '-a', str(n.pid), 'bash', '--norc', '--noprofile', '-i'],
                                stdin=esclavo, stdout=esclavo, stderr=esclavo, env=entorno,
                                cwd='/root' if os.path.isdir('/root') else '/',
                                start_new_session=True, preexec_fn=tty_de_control, close_fds=True)

    # --- acciones guiadas --------------------------------------------------

    def ping(self, nodo_id, destino, cantidad=1):
        p = self.popen(nodo_id, ['ping', '-c', str(int(cantidad)), '-W', '2', str(destino)],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out, _ = _comunicar(p, 10 + 2 * int(cantidad), ['ping', str(destino)])
        return {'codigo': p.returncode, 'salida': out.decode(errors='replace')}

    def pdu(self, nodo_id, ip, protocolo='icmp', puerto=None, ttl=None, tamano=None, cantidad=1):
        """PDU complejo: tráfico REAL desde el namespace del origen y qué respondió la red.

        ICMP: ping (con TTL y tamaño elegidos). TCP: un connect() (SYN → SYN-ACK, RST o nada).
        UDP: un datagrama (respuesta, ICMP "puerto inalcanzable" o nada). La palabra `resultado`
        resume lo observado; `detalle` lo explica para el estudiante.
        """
        if protocolo == 'icmp':
            argv = ['ping', '-c', str(int(cantidad)), '-W', '2']
            if ttl is not None:
                argv += ['-t', str(int(ttl))]
            if tamano is not None:
                argv += ['-s', str(int(tamano))]
            p = self.popen(nodo_id, argv + [str(ip)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            out, _ = _comunicar(p, 10 + 3 * int(cantidad), ['ping', str(ip)])
            salida = out.decode(errors='replace')
            if p.returncode == 0:
                return {'codigo': 0, 'salida': salida, 'resultado': 'respuesta',
                        'detalle': t('Echo reply: el destino respondió.')}
            if 'Time to live exceeded' in salida:
                quien = re.search(r'From (\S+?)(?: |:).*Time to live exceeded', salida)
                return {'codigo': 1, 'salida': salida, 'resultado': 'ttl_excedido',
                        'detalle': t(DETALLE_SONDA['ttl_excedido']).format(quien=quien.group(1) if quien else '?')}
            if 'Unreachable' in salida or 'unreachable' in salida:
                return {'codigo': 1, 'salida': salida, 'resultado': 'inalcanzable',
                        'detalle': t('Destino inalcanzable (sin ruta, o nadie respondió al ARP).')}
            return {'codigo': 1, 'salida': salida, 'resultado': 'sin_respuesta',
                    'detalle': t('Sin respuesta: el eco se perdió o fue filtrado.')}
        argv = [sys.executable, '-I', '-c', SONDA, protocolo, str(ip), str(int(puerto)),
                str(int(ttl)) if ttl is not None else '0']
        p = self.popen(nodo_id, argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out, _ = _comunicar(p, 15, ['PDU', protocolo, str(ip), str(puerto)])
        lineas = out.decode(errors='replace').strip().splitlines()
        resultado, detalle = detalle_sonda(protocolo, lineas[-1] if lineas else '')
        exito = resultado in ('aceptada', 'respuesta')
        nombre = '%s %s:%s' % (protocolo.upper(), ip, puerto)
        return {'codigo': 0 if exito else 1, 'resultado': resultado, 'detalle': detalle,
                'salida': '%s → %s\n%s' % (nombre, resultado, detalle)}

    # --- funciones estilo Packet Tracer -------------------------------------

    def direcciones(self, nodo_id):
        """IPv4 con prefijo que el nodo tiene AHORA (incluye las que entregó el DHCP)."""
        import json
        nodo = self.plan.lab.nodo(nodo_id)
        if nodo.tipo == TipoNodo.switch:
            return []
        datos = json.loads(self._ejecutar(self.nodo(nodo_id), ['ip', '-j', '-4', 'addr']) or '[]')
        return ['%s/%s' % (a['local'], a['prefixlen']) for i in datos for a in i.get('addr_info', [])
                if a.get('family') == 'inet' and not a['local'].startswith('127.')]

    def ip_de(self, nodo_id):
        """IP a la que apuntar un PDU simple: la que el equipo tiene AHORA (la del DHCP o la que se
        cambió en vivo desde el Escritorio) y, si no tiene ninguna, la del diseño."""
        actuales = self.direcciones(nodo_id)
        if actuales:
            return actuales[0].split('/')[0]
        nodo = self.plan.lab.nodo(nodo_id)
        for intf in sorted(nodo.interfaces, key=lambda i: i.puerto):
            if intf.ip is not None:
                return str(intf.ip.ip)
            for sub in intf.subinterfaces:
                return str(sub.ip.ip)
        return None

    def estado_enlaces(self):
        """Estado REAL de cada extremo (operstate de Linux): las luces de los puertos.
        Refleja también lo que el estudiante haga con 'ip link set down' en la terminal."""
        import json
        por_nodo = {}
        for ep in self.plan.por_intf.values():
            por_nodo.setdefault(ep.nodo, []).append(ep)
        estado = {}
        raiz = None
        for nodo_id, extremos in por_nodo.items():
            n = self._nodos.get(nodo_id)
            if n is None:
                continue
            if getattr(n, 'inNamespace', False):
                salida = self._ejecutar(n, ['ip', '-j', 'link'], tolerar=True)
            else:
                if raiz is None:
                    raiz = subprocess.run(['ip', '-j', 'link'], capture_output=True, text=True, timeout=10).stdout
                salida = raiz
            try:
                links = {l['ifname']: l for l in json.loads(salida or '[]')}
            except ValueError:
                links = {}
            for ep in extremos:
                l = links.get(ep.intf)
                arriba = bool(l) and 'UP' in l.get('flags', []) and 'LOWER_UP' in l.get('flags', [])
                estado[ep.intf] = {'enlace': ep.enlace, 'extremo': ep.extremo, 'arriba': arriba,
                                   'operstate': (l or {}).get('operstate', 'ausente')}
        return estado

    def ipconfig(self, nodo_id):
        """Configuración IP actual de una PC o servidor (como "IP Configuration" del Escritorio)."""
        import json
        n = self.nodo(nodo_id)
        nodo = self.plan.lab.nodo(nodo_id)
        intf = nombre_intf(nodo, 0)
        direcciones = self.direcciones(nodo_id)
        rutas = json.loads(self._ejecutar(n, ['ip', '-j', '-4', 'route']) or '[]')
        gateway = next((r.get('gateway') for r in rutas if r.get('dst') == 'default'), None)
        dns = None
        ruta = os.path.join(self.directorio or '', nodo.nombre, 'resolv.conf')
        if self.directorio and os.path.exists(ruta):
            with open(ruta) as f:
                dns = next((l.split()[1] for l in f if l.startswith('nameserver ') and len(l.split()) > 1), None)
        return {'intf': intf, 'ip': direcciones[0] if direcciones else None, 'gateway': gateway, 'dns': dns,
                'mac': self.plan.macs.get(intf)}

    def aplicar_ipconfig(self, nodo_id, modo, ip=None, gateway=None, dns=None):
        """Cambia la configuración IP en vivo: estática (IP, gateway, DNS) o por DHCP."""
        nodo = self.plan.lab.nodo(nodo_id)
        n = self.nodo(nodo_id)
        intf = nombre_intf(nodo, 0)
        self._olvidar_rutas(nodo_id, intf)
        if modo == 'dhcp':
            return self.dhcp(nodo_id)
        self._ejecutar(n, ['ip', '-4', 'addr', 'flush', 'dev', intf])
        if ip is not None:
            self._ejecutar(n, ['ip', 'addr', 'add', str(ip), 'dev', intf])
        self._ejecutar(n, ['ip', 'route', 'del', 'default'], tolerar=True)
        if gateway is not None:
            self._ejecutar(n, ['ip', 'route', 'replace', 'default', 'via', str(gateway)])
        if self.directorio:
            with open(os.path.join(self._dir_nodo(nodo), 'resolv.conf'), 'w') as f:
                if dns is not None:
                    f.write('nameserver %s\n' % dns)
        return {'codigo': 0, 'salida': t('Configuración aplicada en %s.') % intf}

    def navegar(self, nodo_id, url, maximo=262144):
        """Navegador web de la PC: pide la URL con curl DENTRO del namespace del nodo.

        El cuerpo se lee de a trozos y solo hasta `maximo`: al pasarlo se cierra la tubería y curl
        corta la transferencia, así un servidor que manda sin parar no llena la memoria. El código
        HTTP y el tipo salen por stderr (%{stderr} en -w) para llegar aunque el cuerpo se corte.
        """
        argv = ['curl', '-sS', '-m', '5', '--proto', '=http', '--max-redirs', '0', '-o', '-',
                '-w', '%{stderr}\n' + MARCA_CURL + '%{http_code} %{content_type}\n', '--', url]
        p = self.popen(nodo_id, argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        limite = time.monotonic() + 10
        try:
            cuerpo, truncado = leer_acotado(p, maximo, 10)
        finally:
            # Lo que quede sin leer se descarta: curl recibe EPIPE, termina con error 23 y escribe -w.
            p.stdout.close()
            p.stdout = None
        try:
            _, err = p.communicate(timeout=max(0.5, limite - time.monotonic()))
        except subprocess.TimeoutExpired:
            p.kill()
            _, err = p.communicate()
        codigo_http, tipo, error = separar_marca_curl(err)
        codigo = p.returncode
        if truncado and codigo in (23, -signal.SIGPIPE):
            codigo = 0      # el corte lo hizo minired: para el estudiante es una página truncada
        return {'codigo': codigo, 'http': codigo_http, 'tipo': tipo,
                'cuerpo': cuerpo.decode('utf-8', errors='replace'), 'truncado': truncado,
                'error': error if codigo else None}

    def tablas(self, nodo_id):
        """Tablas para la lupa (Inspect): ARP y rutas de un host o router, MAC de un switch."""
        import json
        nodo = self.plan.lab.nodo(nodo_id)
        n = self.nodo(nodo_id)
        if nodo.tipo == TipoNodo.switch:
            vlan = {}
            for intf in nodo.interfaces:
                vlan[nombre_intf(nodo, intf.puerto)] = (t('acceso %d') % intf.vlan if intf.vlan is not None else
                                                        t('troncal %s') % ','.join(map(str, intf.troncal))
                                                        if intf.troncal is not None else '')
            return {'mac': [dict(f, modo=vlan.get(f['intf'], '')) for f in self._fdb(nodo, n)]}
        vecinos = json.loads(self._ejecutar(n, ['ip', '-j', '-4', 'neigh']) or '[]')
        rutas = json.loads(self._ejecutar(n, ['ip', '-j', '-4', 'route']) or '[]')
        origen = {'kernel': t('conectada'), 'ospf': 'OSPF', 'static': t('estática (FRR)'), 'dhcp': 'DHCP', None: t('configurada')}
        return {
            'arp': [{'ip': v.get('dst'), 'mac': v.get('lladdr'), 'intf': v.get('dev'),
                     'estado': ','.join(v.get('state', []))} for v in vecinos],
            'rutas': [{'destino': '0.0.0.0/0' if r.get('dst') == 'default' else r.get('dst'),
                       'via': r.get('gateway'), 'intf': r.get('dev'),
                       'origen': origen.get(r.get('protocol'), r.get('protocol'))} for r in rutas],
        }

    def dhcp(self, nodo_id):
        """Vuelve a pedir la IP por DHCP (para ver DISCOVER/OFFER/REQUEST/ACK en la simulación)."""
        nodo = self.plan.lab.nodo(nodo_id)
        entorno = dict(os.environ, **self._entorno_dhcp(nodo))
        p = self.popen(nodo_id, self._argv_dhcp(nodo), stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, env=entorno)
        out, _ = _comunicar(p, 30, ['udhcpc'])
        return {'codigo': p.returncode, 'salida': out.decode(errors='replace')}

    def diagnostico(self, nodo_id):
        """Estado legible del nodo para el inspector: direcciones, rutas, VLAN, FRR, NAT/ACL, leases."""
        nodo = self.plan.lab.nodo(nodo_id)
        comandos = []
        if nodo.tipo == TipoNodo.switch:
            comandos += [(t('Puertos y VLAN'), ['ovs-vsctl', '--columns=name,tag,trunks,vlan_mode',
                                             'list', 'port']),
                         (t('Tabla MAC (FDB)'), ['ovs-appctl', 'fdb/show', nodo.nombre])]
        else:
            comandos += [(t('Direcciones'), ['ip', '-br', 'addr']), (t('Rutas'), ['ip', 'route']),
                         (t('Vecinos ARP'), ['ip', 'neigh'])]
        if nodo.tipo == TipoNodo.router and nodo.frr:
            comandos += [('FRR: show ip route', ['vtysh', '-c', 'show ip route'])]
            if nodo.ospf:
                comandos += [(t('FRR: vecinos OSPF'), ['vtysh', '-c', 'show ip ospf neighbor'])]
        if nodo.tipo == TipoNodo.router and sv.necesita_nft(nodo):
            comandos += [(t('nftables (ACL y NAT, con contadores)'), ['nft', 'list', 'table', 'ip', 'minired'])]
        secciones = []
        for titulo, argv in comandos:
            if nodo.tipo == TipoNodo.switch and argv[0] == 'ovs-vsctl':
                argv = argv + [nombre_intf(nodo, p) for p in sorted(self._puertos_conectados(nodo))]
            p = self.popen(nodo_id, argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            try:
                salida = _comunicar(p, 10, argv)[0].decode(errors='replace')
            except ErrorRed as e:
                salida = str(e)     # un comando colgado no se lleva las demás secciones
            secciones.append({'titulo': titulo, 'comando': ' '.join(argv), 'salida': salida})
        d = os.path.join(self.directorio or '', nodo.nombre)
        for titulo, archivo in ((t('Concesiones DHCP'), 'dnsmasq.leases'), (t('Log de dnsmasq'), 'dnsmasq.log'),
                                (t('Log del cliente DHCP'), 'dhcp.log'), (t('Log de HTTP'), 'http.log')):
            ruta = os.path.join(d, archivo)
            if self.directorio and os.path.exists(ruta):
                secciones.append({'titulo': titulo, 'comando': None, 'salida': _cola(ruta, 4000)})
        return {'nodo': nodo_id, 'secciones': secciones}

    def instantanea(self):
        """Estado de la red en este momento, para explicar decisiones en la vista OSI:
        rutas, direcciones y vecinos ARP de cada nodo con namespace, y tabla MAC de cada switch."""
        import json
        r = {'ts_ns': time.time_ns(), 'rutas': {}, 'direcciones': {}, 'vecinos': {}, 'fdb': {}}
        for nodo in self.plan.lab.nodos:
            n = self._nodos.get(nodo.id)
            if n is None:
                continue
            if nodo.tipo == TipoNodo.switch:
                r['fdb'][nodo.id] = self._fdb(nodo, n)
                continue
            for clave, argv in (('rutas', ['ip', '-j', '-4', 'route']), ('direcciones', ['ip', '-j', '-4', 'addr']),
                                ('vecinos', ['ip', '-j', '-4', 'neigh'])):
                try:
                    datos = json.loads(self._ejecutar(n, argv) or '[]')
                except (ErrorRed, ValueError, subprocess.TimeoutExpired):
                    datos = []
                if clave == 'direcciones':
                    datos = ['%s/%s' % (a['local'], a['prefixlen']) for i in datos for a in i.get('addr_info', [])
                             if a.get('family') == 'inet' and not a['local'].startswith('127.')]
                r[clave][nodo.id] = datos
        return r

    def _fdb(self, nodo, n):
        """Tabla MAC de OVS como [{intf, vlan, mac}] (el puerto OpenFlow se traduce a su nombre)."""
        import json
        try:
            # Cada bridge numera sus puertos OpenFlow desde 1: el mapa tiene que ser de ESTE bridge
            # (con todas las interfaces de OVS, los números de dos switches se pisan).
            propias = set(self._ejecutar(n, ['ovs-vsctl', 'list-ifaces', nodo.nombre]).split())
            tabla = json.loads(self._ejecutar(n, ['ovs-vsctl', '--format=json', '--columns=name,ofport',
                                                  'list', 'Interface']))
            ofport = {str(fila[1]): fila[0] for fila in tabla['data'] if fila[0] in propias}
            salida = self._ejecutar(n, ['ovs-appctl', 'fdb/show', nodo.nombre])
        except (ErrorRed, ValueError, KeyError, subprocess.TimeoutExpired):
            return []
        filas = []
        for linea in salida.splitlines()[1:]:
            partes = linea.split()
            if len(partes) >= 3:
                filas.append({'intf': ofport.get(partes[0], partes[0]), 'vlan': int(partes[1]),
                              'mac': partes[2]})
        return filas

    def _puertos_conectados(self, nodo):
        r = []
        for e in self.plan.lab.enlaces:
            for ext in (e.a, e.b):
                if ext.nodo == nodo.id:
                    r.append(ext.puerto)
        return r

    def enlace(self, enlace_id, arriba, apagados=()):
        """Baja o sube los dos extremos de un enlace (como desenchufar el cable).

        Al bajar una interfaz, Linux borra las rutas que salen por ella (gateway, estáticas,
        la que dejó el DHCP) y al subirla no las repone: se guardan antes y se reponen después.
        Las rutas que instala FRR (con "proto") las repone zebra. Al subir, el extremo de un
        equipo apagado sigue abajo (el cable vuelve, el equipo no).
        """
        a, b = self.plan.enlaces[enlace_id]
        extremos = [ep for ep in (a, b) if not (arriba and ep.nodo in apagados)]
        if not arriba:
            for ep in extremos:
                self._guardar_rutas(ep)
        for ep in extremos:
            self._ejecutar(self.nodo(ep.nodo), ['ip', 'link', 'set', 'dev', ep.intf,
                                                'up' if arriba else 'down'])
        if arriba:
            for ep in extremos:
                self._reponer_rutas(ep)

    def energia(self, nodo_id, encendido, enlaces_caidos=()):
        """Apagar o encender un equipo, como el botón de Packet Tracer.

        Apagar baja TODAS sus interfaces: del otro lado del cable se pierde la portadora y las
        luces de los dos extremos quedan rojas. Encender las sube (menos las de enlaces bajados
        a mano) y arranca "en limpio": sin tabla ARP (o MAC, en un switch), como recién prendido.
        Los servicios siguen corriendo pero nadie los alcanza mientras está apagado.
        Devuelve los enlaces tocados.
        """
        extremos = [(eid, ep) for eid, par in self.plan.enlaces.items() for ep in par if ep.nodo == nodo_id]
        n = self.nodo(nodo_id)
        if not encendido:
            for _, ep in extremos:
                self._guardar_rutas(ep)
            for _, ep in extremos:
                self._ejecutar(n, ['ip', 'link', 'set', 'dev', ep.intf, 'down'])
            return [eid for eid, _ in extremos]
        subir = [(eid, ep) for eid, ep in extremos if eid not in enlaces_caidos]
        for _, ep in subir:
            self._ejecutar(n, ['ip', 'link', 'set', 'dev', ep.intf, 'up'])
        if self.plan.lab.nodo(nodo_id).tipo == TipoNodo.switch:
            self._ejecutar(n, ['ovs-appctl', 'fdb/flush', self.plan.lab.nodo(nodo_id).nombre], tolerar=True)
        else:
            self._ejecutar(n, ['ip', 'neigh', 'flush', 'all'], tolerar=True)
            for _, ep in subir[:1]:
                self._reponer_rutas(ep)
        return [eid for eid, _ in subir]

    def _guardar_rutas(self, ep):
        """Foto de las rutas manuales que Linux va a borrar al bajar `ep.intf`.

        Cada foto reemplaza, por destino y métrica, lo pendiente del nodo (un gateway cambiado
        después de un apagado anterior no deja el viejo). Lo pendiente de otra interfaz que ya
        estaba caída no se pierde: esas rutas ya no aparecen y la foto nueva no las nombra.
        """
        if ep.tipo == TipoNodo.switch:
            return
        rutas = self._rutas_actuales(self.nodo(ep.nodo))
        self._rutas_guardadas.setdefault(ep.nodo, {}).update(rutas_manuales(rutas, [ep.intf]))

    def _reponer_rutas(self, ep):
        """Repone lo pendiente del nodo y lo olvida. Lo que falla (sale por otro enlace que
        sigue caído) queda pendiente hasta que ese enlace suba."""
        pendientes = self._rutas_guardadas.get(ep.nodo)
        if not pendientes:
            return
        n = self.nodo(ep.nodo)
        # Primero las específicas y al final la de defecto, como las escribiría el estudiante.
        for clave, ruta in sorted(pendientes.items(), key=lambda kv: kv[0][0] == 'default'):
            if self._intentar(n, ['ip', 'route', 'replace', *ruta]):
                del pendientes[clave]
        if not pendientes:
            del self._rutas_guardadas[ep.nodo]

    def _olvidar_rutas(self, nodo_id, intf):
        """La configuración IP nueva manda: no se repone después lo guardado de esa interfaz."""
        pendientes = self._rutas_guardadas.get(nodo_id, {})
        for clave, argv in list(pendientes.items()):
            dev = argv[argv.index('dev') + 1] if 'dev' in argv else ''
            if _sale_por({'dev': dev}, [intf]):
                del pendientes[clave]

    def _rutas_actuales(self, n):
        import json
        try:
            datos = json.loads(self._ejecutar(n, ['ip', '-j', '-4', 'route']) or '[]')
        except ValueError:
            return []
        return datos if isinstance(datos, list) else []

    def _intentar(self, n, argv):
        p = n.popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        _comunicar(p, 20, argv)
        return p.returncode == 0


def _cola(ruta, maximo=600):
    try:
        with open(ruta, 'rb') as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - maximo))
            return f.read().decode(errors='replace').strip()
    except OSError:
        return ''
