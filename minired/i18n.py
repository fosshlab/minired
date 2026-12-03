"""Idiomas de minired: castellano (original), inglés y portugués.

Los textos se escriben en castellano y se traducen con t('texto en castellano'): los catálogos
(minired/idiomas/en.py y pt.py) usan ese mismo texto como clave, así que un texto sin traducir
sale en castellano en lugar de romperse. Los textos que se definen al importar (tablas a nivel
de módulo) se marcan con N_() y se traducen con t() en el momento de usarlos.

El idioma de cada pedido llega en la cabecera X-Idioma (o ?idioma= en los WebSocket); el
servidor lo pone en una variable de contexto, que el Worker propaga a su hilo. Fuera de un
pedido (hilos de captura, la CLI) vale el idioma por defecto: el último que pidió la interfaz,
o el de la variable LANG.
"""

import contextvars
import os

IDIOMAS = ('es', 'en', 'pt')
_actual = contextvars.ContextVar('minired_idioma', default=None)
_por_defecto = 'es'
_catalogos = {}


def normalizar(codigo):
    """'en-US' → 'en'; cualquier cosa desconocida → None."""
    c = (codigo or '').strip().lower()[:2]
    return c if c in IDIOMAS else None


def idioma():
    return _actual.get() or _por_defecto


def fijar(codigo):
    """Fija el idioma del contexto actual (un pedido) y lo recuerda como idioma por defecto."""
    global _por_defecto
    c = normalizar(codigo)
    if c:
        _actual.set(c)
        _por_defecto = c
    return idioma()


def fijar_por_defecto(codigo):
    global _por_defecto
    _por_defecto = normalizar(codigo) or _por_defecto


def catalogo(codigo):
    if codigo not in _catalogos:
        if codigo == 'en':
            from .idiomas.en import TEXTOS
        elif codigo == 'pt':
            from .idiomas.pt import TEXTOS
        else:
            TEXTOS = {}
        _catalogos[codigo] = TEXTOS
    return _catalogos[codigo]


def t(texto):
    if not isinstance(texto, str):
        return texto
    c = idioma()
    if c == 'es':
        return texto
    return catalogo(c).get(texto, texto)


def N_(texto):
    """Marca un texto para traducir más tarde (lo detectan las pruebas de catálogo)."""
    return texto


fijar_por_defecto(os.environ.get('MINIRED_IDIOMA'))
