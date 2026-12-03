"""`minired gui`: servidor de la interfaz web, con token.

Por defecto escucha solo en 127.0.0.1. El modo alojado (--escuchar, --host, --origen-extra,
--token-env, --vence) sirve para una VM descartable detrás de un proxy HTTPS.
"""

import argparse
import os
import sys
import time

from . import __version__
from .i18n import fijar_por_defecto, t


def escribir_token(ruta, token):
    """Corre como root: no sigue enlaces simbólicos ni hereda los permisos de un archivo que ya
    estaba (por ejemplo, /tmp/token creado antes por otro usuario con 0644)."""
    try:
        os.unlink(ruta)               # si es un enlace, se borra el enlace y no su destino
    except FileNotFoundError:
        pass
    fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as f:
        os.fchmod(fd, 0o600)          # el modo de os.open pasa por la umask
        f.write(token)


def main(argv=None):
    fijar_por_defecto(os.environ.get('MINIRED_IDIOMA') or os.environ.get('LANG'))
    parser = argparse.ArgumentParser(prog='minired', description=t('Capa educativa sobre Mininet'))
    parser.add_argument('--version', action='version', version='minired ' + __version__)
    sub = parser.add_subparsers(dest='comando', required=True)
    gui = sub.add_parser('gui', help=t('abrir la interfaz web'))
    gui.add_argument('--puerto', type=int, default=8787)
    gui.add_argument('--origen-extra', action='append', default=[],
                     help=t('origen adicional permitido (p. ej. el servidor de desarrollo de Vite)'))
    gui.add_argument('--token-archivo',
                     help=t('escribir el token en este archivo (permisos 0600) para pruebas automáticas'))
    gui.add_argument('--capturas', help=t('directorio base de las capturas (por defecto, el temporal)'))
    gui.add_argument('--escuchar', default='127.0.0.1', metavar='IP',
                     help=t('dirección IPv4 donde escuchar (por defecto 127.0.0.1)'))
    gui.add_argument('--host', action='append', default=[], metavar='NOMBRE',
                     help=t('valor adicional permitido en la cabecera Host (p. ej. el nombre que atiende el proxy)'))
    gui.add_argument('--token-env', metavar='VAR',
                     help=t('tomar el token de esta variable de entorno (al menos 32 caracteres) en vez de generarlo'))
    gui.add_argument('--vence', type=int, metavar='EPOCH',
                     help=t('fin de la sesión (segundos desde 1970): entonces se detiene la red y no se aceptan cambios'))
    args = parser.parse_args(argv)

    # Las validaciones van antes de pedir root: así se prueban sin privilegios.
    from .servidor.seguridad import direccion_escucha, host_permitido, nuevo_token, token_de_entorno
    try:
        escuchar, local = direccion_escucha(args.escuchar)
        hosts = [host_permitido(h) for h in args.host]
        token = token_de_entorno(args.token_env, os.environ) if args.token_env else nuevo_token()
    except ValueError as exc:
        parser.error(str(exc))
    if not 1024 <= args.puerto <= 65535:
        parser.error(t('puerto fuera de rango'))
    if args.vence is not None and args.vence <= time.time():
        parser.error(t('--vence ya pasó'))
    if args.token_env:
        # Las terminales y los procesos de Mininet heredarían el entorno: el token no va con ellos.
        os.environ.pop(args.token_env, None)

    if os.geteuid() != 0:
        print(t('minired gui necesita root (Mininet crea namespaces, veth y bridges OVS).\n'
              'Ejecutalo con sudo dentro de la VM de laboratorio.'), file=sys.stderr)
        return 1

    import uvicorn

    from .runtime.controlador import Controlador
    from .runtime.edunet import RedMininet
    from .servidor.app import crear_app
    from .servidor.seguridad import Config

    config = Config(puerto=args.puerto, token=token, origenes_extra=args.origen_extra,
                    hosts_extra=hosts, vence=args.vence)
    if args.token_archivo:
        try:
            escribir_token(args.token_archivo, config.token)
        except OSError as exc:
            print(t('no se pudo escribir el token en %s: %s') % (args.token_archivo, exc), file=sys.stderr)
            return 1
    os.umask(0o077)
    app = crear_app(Controlador(RedMininet, args.capturas), config)
    if not local:
        print(t('aviso: escuchando en %s, fuera de esta máquina. Dejalo solo detrás de un proxy HTTPS '
                'y de un firewall que no deje llegar a nadie más.') % escuchar, file=sys.stderr)
    if args.token_env:
        # El token lo tiene quien lo entregó: no se escribe en la salida (suele ir a un registro).
        print(t('\n  minired %s\n  Escuchando en %s:%d (token tomado de %s)\n')
              % (__version__, escuchar, args.puerto, args.token_env), flush=True)
    else:
        print(t('\n  minired %s\n  Abrí en el navegador de esta máquina:\n\n    http://127.0.0.1:%d/#token=%s\n')
              % (__version__, args.puerto, config.token), flush=True)
    # proxy_headers=False: X-Forwarded-* no cambia la dirección del cliente ni el esquema.
    uvicorn.run(app, host=escuchar, port=args.puerto, log_level='warning', proxy_headers=False,
                server_header=False, date_header=False, ws_max_size=1 << 20)
    return 0


if __name__ == '__main__':
    sys.exit(main())
