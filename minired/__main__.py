"""`minired gui`: servidor local de la interfaz web (solo 127.0.0.1, con token)."""

import argparse
import os
import sys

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
    args = parser.parse_args(argv)

    if os.geteuid() != 0:
        print(t('minired gui necesita root (Mininet crea namespaces, veth y bridges OVS).\n'
              'Ejecutalo con sudo dentro de la VM de laboratorio.'), file=sys.stderr)
        return 1
    if not 1024 <= args.puerto <= 65535:
        parser.error(t('puerto fuera de rango'))

    import uvicorn

    from .runtime.controlador import Controlador
    from .runtime.edunet import RedMininet
    from .servidor.app import crear_app
    from .servidor.seguridad import Config, nuevo_token

    config = Config(puerto=args.puerto, token=nuevo_token(), origenes_extra=args.origen_extra)
    if args.token_archivo:
        try:
            escribir_token(args.token_archivo, config.token)
        except OSError as exc:
            print(t('no se pudo escribir el token en %s: %s') % (args.token_archivo, exc), file=sys.stderr)
            return 1
    os.umask(0o077)
    app = crear_app(Controlador(RedMininet, args.capturas), config)
    print(t('\n  minired %s\n  Abrí en el navegador de esta máquina:\n\n    http://127.0.0.1:%d/#token=%s\n')
          % (__version__, args.puerto, config.token), flush=True)
    uvicorn.run(app, host='127.0.0.1', port=args.puerto, log_level='warning', proxy_headers=False,
                server_header=False, date_header=False, ws_max_size=1 << 20)
    return 0


if __name__ == '__main__':
    sys.exit(main())
