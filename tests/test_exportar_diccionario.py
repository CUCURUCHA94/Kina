"""Pruebas del exportador de candidatos del diccionario"""

import csv
from contextlib import contextmanager
from decimal import Decimal
from unittest.mock import Mock

from src.database import exportar_diccionario as exportador


class CursorFalso:
    def __init__(self, filas):
        self.filas = filas
        self.consultas = []

    def __enter__(self):
        return self

    def __exit__(self, tipo, valor, traza):
        return False

    def execute(self, consulta):
        self.consultas.append(consulta)

    def fetchall(self):
        return self.filas


class ConexionFalsa:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor


@contextmanager
def conexion_falsa(conexion):
    yield conexion


def preparar_exportacion(monkeypatch, tmp_path, filas):
    cursor = CursorFalso(filas)
    conexion = ConexionFalsa(cursor)
    monkeypatch.setattr(
        exportador, 'gestionar_conexion',
        lambda: conexion_falsa(conexion))
    monkeypatch.setattr(exportador.settings, 'DATOS_DIR', tmp_path)
    return cursor


def test_exporta_siete_columnas_acentos_y_alias_generico(
        monkeypatch, tmp_path):
    filas = [
        (
            'Café molido', 'kg', 'Cafe molido 250 g', 'Tienda Ñandú',
            'fijo', Decimal('0.250'), 'kg',
        ),
        (
            'Limón', 'ud', 'Limón', None, 'variable', None, None,
        ),
    ]
    cursor = preparar_exportacion(monkeypatch, tmp_path, filas)
    logger_falso = Mock()
    monkeypatch.setattr(exportador, 'logger', logger_falso)

    assert exportador.exportar_diccionario() is True

    ruta = tmp_path / 'diccionario_alias.revisar.csv'
    with ruta.open(encoding='utf-8', newline='') as archivo:
        filas_csv = list(csv.reader(archivo))
    assert filas_csv == [
        [
            'producto', 'unidad_base', 'alias', 'establecimiento',
            'formato_modo', 'formato_cantidad', 'formato_unidad',
        ],
        [
            'Café molido', 'kg', 'Cafe molido 250 g', 'Tienda Ñandú',
            'fijo', '0.250', 'kg',
        ],
        ['Limón', 'ud', 'Limón', '', 'variable', '', ''],
    ]
    assert len(filas_csv[0]) == 7
    assert not (tmp_path / 'diccionario_alias.csv').exists()

    consulta = cursor.consultas[0].lower()
    assert 'from kina.alias_productos as a' in consulta
    assert 'join kina.productos as p' in consulta
    assert 'left join kina.establecimientos as e' in consulta
    assert 'a.verificado is true' in consulta
    assert 'p.verificado is true' in consulta
    assert 'transacciones' not in consulta
    assert 'lineas_ticket' not in consulta
    assert 'logs' not in consulta


def test_conflicto_no_crea_csv_y_emite_aviso(monkeypatch, tmp_path):
    filas = [
        ('Manzana', 'kg', 'Manzana', None, None, None, None),
        ('Pera', 'kg', 'Manzana', None, None, None, None),
    ]
    preparar_exportacion(monkeypatch, tmp_path, filas)
    logger_falso = Mock()
    monkeypatch.setattr(exportador, 'logger', logger_falso)

    assert exportador.exportar_diccionario() is False

    assert not (tmp_path / 'diccionario_alias.revisar.csv').exists()
    logger_falso.warning.assert_called_once()
    assert 'Manzana' not in str(logger_falso.warning.call_args)
    assert 'Pera' not in str(logger_falso.warning.call_args)
