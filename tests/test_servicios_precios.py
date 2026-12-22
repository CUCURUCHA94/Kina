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
        self.filas = []

    def execute(self, sql, parametros=None):
        self.sql = sql
        self.parametros = parametros or ()

    def fetchall(self):
        if (
            'ap.id_establecimiento IS NULL' in self.sql
            and self.parametros == ('harina economica',)
        ):
            return [(7, 'Harina económica', 12, False, self.confianza)]
        return []


class CursorAliasVerificado:
    def __init__(self, filas):
        self.filas = filas
        self.sql = ''
        self.parametros = ()

    def execute(self, sql, parametros=None):
        self.sql = sql
        self.parametros = parametros or ()

    def fetchall(self):
        return self.filas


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
        patch.object(
            precios, 'buscar_producto_por_alias_verificado',
            return_value={
                'id_producto': 7,
                'id_alias': 12,
                'nombre_estandar': 'Harina de trigo',
            },
        ) as buscar,
        patch.object(precios, 'listar_productos') as productos,
    ):
        resultado = precios.resolver_producto('  HARÍNA!! ')

    assert resultado == {
        'id_producto': 7,
        'id_alias': 12,
        'nombre_estandar': 'Harina de trigo',
    }
    buscar.assert_called_once_with('harina')
    productos.assert_not_called()


def test_alias_generico_no_verificado_no_resuelve_por_si_solo():
    cursor = CursorAliasBaja()
    with (
        patch.object(catalogo, '_obtener_cursor', lambda: cursor_falso(cursor)),
        patch.object(precios, 'listar_productos', return_value=[]),
    ):
        resultado = precios.resolver_producto('harina económica')

    assert resultado is None
    assert 'ap.id_establecimiento IS NULL' in cursor.sql
    assert cursor.parametros == ('harina economica',)


def test_nombre_estandar_normalizado_debe_ser_inequivoco():
    productos = [
        {'id_producto': 7, 'nombre_estandar': 'Harína', 'unidad_base': 'kg'},
        {'id_producto': 8, 'nombre_estandar': 'Harina!', 'unidad_base': 'kg'},
    ]
    with (
        patch.object(
            precios, 'buscar_producto_por_alias_verificado', return_value=None,
        ),
        patch.object(precios, 'listar_productos', return_value=productos),
    ):
        resultado = precios.resolver_producto('HARINA')

    assert resultado is None


def test_nombre_estandar_normalizado_exacto_resuelve_producto():
    productos = [{
        'id_producto': 7,
        'nombre_estandar': 'Café molido',
        'unidad_base': 'kg',
    }]
    with (
        patch.object(
            precios, 'buscar_producto_por_alias_verificado', return_value=None,
        ),
        patch.object(precios, 'listar_productos', return_value=productos),
    ):
        resultado = precios.resolver_producto('CAFE MOLIDO!!')

    assert resultado == {
        'id_producto': 7,
        'nombre_estandar': 'Café molido',
        'unidad_base': 'kg',
        'id_alias': None,
    }


def test_un_producto_parecido_no_resuelve_la_consulta():
    productos = [{
        'id_producto': 7,
        'nombre_estandar': 'Harina integral',
        'unidad_base': 'kg',
    }]
    with (
        patch.object(
            precios, 'buscar_producto_por_alias_verificado', return_value=None,
        ),
        patch.object(precios, 'listar_productos', return_value=productos),
    ):
        resultado = precios.resolver_producto('harina de trigo')

    assert resultado is None


def test_alias_generico_verificado_ambiguo_no_resuelve_producto():
    cursor = CursorAliasVerificado([
        (7, 'Harina de trigo', 12, True, 0.8),
        (8, 'Harina integral', 13, True, 0.8),
    ])
    with (
        patch.object(catalogo, '_obtener_cursor', lambda: cursor_falso(cursor)),
        patch.object(precios, 'listar_productos', return_value=[]),
    ):
        resultado = precios.resolver_producto('harina económica')

    assert resultado is None
    assert 'ap.id_establecimiento IS NULL' in cursor.sql


def test_alias_generico_verificado_muestra_nombre_estandar_de_base():
    cursor = CursorAliasVerificado([
        (7, 'Harina de trigo', 12, True, 0.2),
    ])
    ranking = [{
        'establecimiento': 'Tienda',
        'precio_por_base': 1.25,
        'unidad_base': 'kg',
        'fecha_hora': datetime(2026, 5, 3),
    }]
    with (
        patch.object(catalogo, '_obtener_cursor', lambda: cursor_falso(cursor)),
        patch.object(
            precios, 'interpretar_consulta',
            return_value={
                'producto': 'harina económica',
                'establecimiento': None,
            },
        ),
        patch.object(precios, 'listar_productos') as productos,
        patch.object(precios, 'ranking_precio_por_base', return_value=ranking),
        patch.object(precios, 'contar_sin_medida', return_value=0),
    ):
        respuesta = precios.responder_consulta('precio harina económica')

    assert respuesta.startswith('Producto: Harina de trigo\n')
    assert 'Producto: harina económica' not in respuesta
    assert '1 · Tienda · 1,25 €/kg · 3 may' in respuesta
    assert 'ap.id_establecimiento IS NULL' in cursor.sql
    productos.assert_not_called()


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
            return_value={
                'id_producto': 7,
                'id_alias': None,
                'nombre_estandar': 'Harina de trigo',
            },
        ),
    ):
        respuesta = precios.responder_consulta('precio harina')

    assert respuesta == (
        'Producto: Harina de trigo\n'
        '1 · Tienda · 1,25 €/kg · 3 may\n'
        '3 compras sin peso no incluidas'
    )
    assert len(cursor.consultas) == 2
    assert cursor.consultas[1][1] == (7,)


def test_responder_consulta_sugiere_producto_por_nombre_parecido():
    with (
        patch.object(
            precios, 'interpretar_consulta',
            return_value={'producto': 'moras', 'establecimiento': None},
        ),
        patch.object(precios, 'resolver_producto', return_value=None),
        patch.object(
            precios, 'listar_productos_similares',
            return_value=[{
                'id_producto': 7,
                'nombre_estandar': 'mora',
                'unidad_base': 'kg',
            }],
        ),
    ):
        respuesta = precios.responder_consulta('precio de moras')

    assert 'No puedo identificar con seguridad «moras»' in respuesta
    assert '¿Quizá buscabas uno de estos?' in respuesta
    assert '· mora (kg)' in respuesta


def test_precio_mas_barato_filtra_tienda_y_unidad_antes_del_minimo():
    filas = [
        {
            'establecimiento': None,
            'precio_por_base': 0.1,
            'unidad_base': 'kg',
        },
        {
            'establecimiento': 'Tienda con otra unidad',
            'precio_por_base': 0.2,
            'unidad_base': 'l',
        },
        {
            'establecimiento': ' ',
            'precio_por_base': 0.3,
            'unidad_base': 'kg',
        },
        {
            'establecimiento': 'Tienda cara',
            'precio_por_base': 4,
            'unidad_base': 'kg',
        },
        {
            'establecimiento': 'Tienda barata',
            'precio_por_base': 2,
            'unidad_base': 'kg',
        },
    ]
    with patch.object(
            precios, 'ranking_precio_por_base',
            return_value=filas) as ranking:
        resultado = precios.precio_mas_barato_por_base(9, 'kg')

    ranking.assert_called_once_with(9, limite=None)
    assert resultado == filas[-1]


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
