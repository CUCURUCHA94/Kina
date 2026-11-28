from contextlib import contextmanager
from unittest.mock import patch

import pytest

from src.database import catalogo


class CursorFalso:
    def __init__(self, filas):
        self.filas = iter(filas)
        self.consultas = []

    def execute(self, sql, parametros=None):
        self.consultas.append((sql, parametros))

    def fetchone(self):
        return next(self.filas)


@contextmanager
def cursor_falso(cursor):
    yield cursor


def usar_cursor(cursor):
    return patch.object(catalogo, '_obtener_cursor', lambda: cursor_falso(cursor))


def test_crear_categoria_normaliza_y_crea():
    cursor = CursorFalso([(4,)])
    with usar_cursor(cursor):
        assert catalogo.crear_categoria('  Frutas  ') == (4, True)
    assert cursor.consultas[0][1] == ('frutas',)


def test_crear_categoria_devuelve_existente_sin_distinguir_mayusculas():
    cursor = CursorFalso([None, (7,)])
    with usar_cursor(cursor):
        assert catalogo.crear_categoria('FRUTAS') == (7, False)


def test_crear_categoria_vacia():
    with pytest.raises(ValueError):
        catalogo.crear_categoria('  ')


def test_renombrar_categoria_ok_duplicada_y_no_existe():
    cursor = CursorFalso([(1,), None])
    with usar_cursor(cursor):
        assert catalogo.renombrar_categoria(1, '  Hogar ') == 'ok'

    cursor = CursorFalso([(1,), (2,)])
    with usar_cursor(cursor):
        assert catalogo.renombrar_categoria(1, ' HOGAR ') == 'duplicada'

    cursor = CursorFalso([None])
    with usar_cursor(cursor):
        assert catalogo.renombrar_categoria(9, 'Hogar') == 'no_existe'


def test_renombrar_categoria_vacia():
    with pytest.raises(ValueError):
        catalogo.renombrar_categoria(1, ' ')


def test_renombrar_producto_ok_duplicado_y_no_existe():
    cursor = CursorFalso([(1,)])
    with usar_cursor(cursor), patch.object(catalogo, 'buscar_producto_por_nombre', return_value=None):
        assert catalogo.renombrar_producto(1, '  CAFÉ!! ') == 'ok'
    assert cursor.consultas[-1][1] == ('cafe', 1)

    cursor = CursorFalso([(1,)])
    with usar_cursor(cursor), patch.object(catalogo, 'buscar_producto_por_nombre', return_value=2):
        assert catalogo.renombrar_producto(1, 'cafe') == 'duplicado'

    cursor = CursorFalso([None])
    with usar_cursor(cursor), patch.object(catalogo, 'buscar_producto_por_nombre') as buscar:
        assert catalogo.renombrar_producto(9, 'cafe') == 'no_existe'
        buscar.assert_not_called()


def test_renombrar_producto_vacio():
    with pytest.raises(ValueError):
        catalogo.renombrar_producto(1, ' !!! ')
