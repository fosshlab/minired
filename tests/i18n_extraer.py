"""Extrae los textos marcados con t('...') o N_('...') en el paquete minired (para las pruebas de catálogo)."""

import ast
import pathlib

RAIZ = pathlib.Path(__file__).resolve().parent.parent / 'minired'


def textos():
    vistos = {}
    for f in sorted(RAIZ.rglob('*.py')):
        if 'idiomas' in f.parts:
            continue
        for n in ast.walk(ast.parse(f.read_text())):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ('t', 'N_')
                    and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)):
                vistos.setdefault(n.args[0].value, '%s:%d' % (f.relative_to(RAIZ.parent), n.lineno))
    return vistos


if __name__ == '__main__':
    for texto in textos():
        print(repr(texto))
