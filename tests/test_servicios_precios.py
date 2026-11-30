from contextlib import contextmanager
from datetime import datetime
from unittest.mock import patch

import pytest

from src.database import catalogo, transacciones
from src.servicios import precios


class CursorFalso:
    def __init__(self, respuestas=()):
        self.respuestas = iter(respuestas)
        self.consultas = []
        self.description = None
        self.filas = []

    def execute(self, sql, parametros=None):
        self.consultas.append((sql, parametros))
        if 'v_precio_por_base' in sql:
            self.description = [
                (nombre,) for nombre in (
                    'id_producto', 'nombre_estandar', 'id_establecimiento',
                    'establecimiento', 'fecha_hora', 'precio_por_base',
                    'unidad_base', 'cantidad_medida',
                )
            ]
            self.filas = [(
                7, 'harina', 2, 'Tienda', datetime(2026, 5, 3),
                1.25, 'kg', 1.0,
            )]
        else:
            self.description = None

    def fetchone(self):
        try:
            return next(self.respuestas)
        except StopIteration:
            return (3,) if self.description is None else None

    def fetchall(self):
        return self.filas


class CursorAliasBaja:
    confianza = 0.2

    def __init__(self):
        self.sql = ''
        self.parametros = ()

    def execute(self, sql, parametros=None):
        self.sql = sql
        self.parametros = parametros or ()

    def fetchone(self):
        if (
            'WHERE alias = %s AND id_establecimiento = %s' in self.sql
            and self.parametros == ('harina economica', None)
            and self.confianza < 0.5
            and 'confianza' not in self.sql.lower()
        ):
            return (7, 12)
        return None


@contextmanager
def conexion_falsa(cursor):
    class Conexion:
        @contextmanager
        def cursor(self):
            yield cursor

    yield Conexion()


@contextmanager
def cursor_falso(cursor):
    yield cursor


def test_resolver_producto_usa_alias_exacto_normalizado():
    with (
        patch.object(precios, 'buscar_producto_por_alias', return_value=(7, 12)) as buscar,
        patch.object(precios, 'listar_productos_similares') as similares,
    ):
        resultado = precios.resolver_producto('  HARÍNA!! ')

    assert resultado == {'id_producto': 7, 'id_alias': 12}
    buscar.assert_called_once_with('harina', None)
    similares.assert_not_called()


@pytest.mark.xfail(
    strict=True,
    reason='La búsqueda de alias no filtra por confianza y acepta coincidencias débiles.',
)
def test_resolver_producto_no_acepta_alias_con_confianza_baja():
    # Una fila con confianza 0.2 no debería resolverse como alias exacto.
    cursor = CursorAliasBaja()
    with (
        patch.object(catalogo, '_obtener_cursor', lambda: cursor_falso(cursor)),
        patch.object(precios, 'listar_productos_similares', return_value=[]),
    ):
        resultado = precios.resolver_producto('harina económica')

    assert resultado is None


def test_responder_consulta_informa_compras_sin_medida():
    cursor = CursorFalso()
    with (
        patch.object(precios, 'gestionar_conexion', lambda: conexion_falsa(cursor)),
        patch.object(
            precios, 'interpretar_consulta',
            return_value={'producto': 'harina', 'establecimiento': None},
        ),
        patch.object(
            precios, 'resolver_producto',
            return_value={'id_producto': 7, 'id_alias': None},
        ),
    ):
        respuesta = precios.responder_consulta('precio harina')

    assert respuesta == (
        '1 · Tienda · 1,25 €/kg · 3 may\n'
        '3 compras sin peso no incluidas'
    )
    assert len(cursor.consultas) == 2
    assert cursor.consultas[1][1] == (7,)


@pytest.mark.parametrize(
    ('unidad_entrada', 'unidad_base_producto', 'cantidad', 'esperada', 'precio_base'),
    [
        ('kg', 'kg', 2, 2, 5),
        ('g', 'kg', 500, 0.5, 20),
        ('l', 'l', 2, 2, 5),
        ('ml', 'l', 500, 0.5, 20),
    ],
)
def test_insertar_linea_calcula_precio_por_unidad_base(
    unidad_entrada, unidad_base_producto, cantidad, esperada, precio_base,
):
    cursor = CursorFalso(respuestas=((unidad_base_producto,), (31,)))
    with patch.object(transacciones, 'obtener_formato_alias', return_value=None):
        transacciones.insertar_linea(
            id_transaccion=1,
            id_producto=7,
            id_alias=None,
            nombre_original_ticket='harina',
            cantidad=cantidad,
            unidad_medida=unidad_entrada,
            precio_unitario_medida=None,
            importe_linea=10,
            cursor=cursor,
        )

    parametros_insert = cursor.consultas[-1][1]
    assert parametros_insert[8] == pytest.approx(esperada)
    assert parametros_insert[9] == unidad_base_producto
    assert parametros_insert[10] == pytest.approx(precio_base)
