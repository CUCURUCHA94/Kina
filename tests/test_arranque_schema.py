from contextlib import contextmanager
from copy import deepcopy
from unittest.mock import Mock

import pytest

from src.database import aplicar_schema


class CursorFalso:
    def __init__(self, base):
        self.base = base
        self.resultados = []

    def __enter__(self):
        return self

    def __exit__(self, tipo, valor, traza):
        return False

    def execute(self, consulta, parametros=None):
        sql = ' '.join(consulta.lower().split())
        self.base.consultas.append((sql, parametros))
        if sql.startswith('select nspname'):
            self.resultados = [(nombre,) for nombre in self.base.esquemas]
        elif sql.startswith('select n.nspname, c.relname'):
            self.resultados = [
                (esquema, nombre, tipo, columna or None)
                for (esquema, nombre), (tipo, columnas)
                in self.base.objetos.items()
                for columna in (sorted(columnas) or [None])
            ]
        elif sql.startswith('select pg_catalog.pg_advisory_xact_lock'):
            self.base.bloqueos += 1
        elif sql.startswith('create schema'):
            self.base.esquemas = {'public', 'kina', 'logs'}
            self.base.objetos = {
                clave: (tipo, set(columnas))
                for clave, (tipo, columnas)
                in aplicar_schema.OBJETOS_ESPERADOS.items()
            }
            self.base.esquema_aplicado += 1
        else:
            raise AssertionError(f'Consulta inesperada: {sql}')

    def fetchall(self):
        return self.resultados


class ConexionFalsa:
    def __init__(self, base):
        self.base = base

    def cursor(self):
        return CursorFalso(self.base)


class BaseFalsa:
    def __init__(self, esquemas=None, objetos=None):
        self.esquemas = set(esquemas or {'public'})
        self.objetos = deepcopy(objetos or {})
        self.consultas = []
        self.bloqueos = 0
        self.esquema_aplicado = 0
        self.commits = 0
        self.rollbacks = 0

    @contextmanager
    def gestionar_conexion(self):
        estado = deepcopy((self.esquemas, self.objetos, self.esquema_aplicado))
        try:
            yield ConexionFalsa(self)
            self.commits += 1
        except Exception:
            self.esquemas, self.objetos, self.esquema_aplicado = estado
            self.rollbacks += 1
            raise


def preparar(monkeypatch, base, tmp_path):
    monkeypatch.setenv('DB_HOST', 'postgres-pruebas')
    monkeypatch.setenv('DB_NAME', 'kina_pruebas_desechable')
    monkeypatch.setattr(aplicar_schema.settings, 'DB_NAME', 'kina_pruebas_desechable')
    monkeypatch.setattr(aplicar_schema.settings, 'DATOS_DIR', tmp_path)
    monkeypatch.setattr(
        aplicar_schema, 'gestionar_conexion', base.gestionar_conexion)
    monkeypatch.setattr(aplicar_schema.logger, 'error', Mock())
    monkeypatch.setattr(aplicar_schema.logger, 'info', Mock())
    (tmp_path / 'schema.sql').write_text(
        'CREATE SCHEMA kina;', encoding='utf-8')
    monkeypatch.setattr(aplicar_schema, 'importar_diccionario', Mock())


def test_inicializa_base_vacia_en_transaccion(monkeypatch, tmp_path, capsys):
    base = BaseFalsa()
    preparar(monkeypatch, base, tmp_path)

    assert aplicar_schema.main(['--si-vacia']) == 0

    assert base.esquema_aplicado == 1
    assert base.bloqueos == 1
    assert base.commits == 1
    assert base.rollbacks == 0
    aplicar_schema.importar_diccionario.assert_called_once()
    argumentos = aplicar_schema.importar_diccionario.call_args.kwargs
    assert isinstance(argumentos['cursor'], CursorFalso)
    assert argumentos['registrar'] is False
    assert 'inicializada correctamente' in capsys.readouterr().out


def test_segundo_arranque_omite_sql_semilla_y_bloqueo(
        monkeypatch, tmp_path, capsys):
    base = BaseFalsa(
        {'public', 'kina', 'logs'},
        {
            clave: (tipo, set(columnas))
            for clave, (tipo, columnas)
            in aplicar_schema.OBJETOS_ESPERADOS.items()
        },
    )
    preparar(monkeypatch, base, tmp_path)

    assert aplicar_schema.main(['--si-vacia']) == 0

    assert base.esquema_aplicado == 0
    assert base.bloqueos == 0
    aplicar_schema.importar_diccionario.assert_not_called()
    assert 'inicialización omitida' in capsys.readouterr().out


@pytest.mark.parametrize(
    ('esquemas', 'objetos', 'impedimento'),
    [
        (
            {'public', 'kina'},
            {('kina', 'productos'): ('r', {'id_producto'})},
            'falta el objeto kina.alias_productos',
        ),
        (
            {'public', 'otra_aplicacion'},
            {('otra_aplicacion', 'datos'): ('r', {'id'})},
            'esquema ajeno otra_aplicacion',
        ),
    ],
)
def test_rechaza_base_parcial_o_ajena_sin_escribir(
        monkeypatch, tmp_path, capsys, esquemas, objetos, impedimento):
    base = BaseFalsa(esquemas, objetos)
    preparar(monkeypatch, base, tmp_path)

    assert aplicar_schema.main(['--si-vacia']) == 1

    assert base.esquema_aplicado == 0
    assert base.bloqueos == 0
    assert base.commits == 0
    aplicar_schema.importar_diccionario.assert_not_called()
    assert impedimento in capsys.readouterr().out


def test_error_de_semilla_revierte_el_esquema(monkeypatch, tmp_path, capsys):
    base = BaseFalsa()
    preparar(monkeypatch, base, tmp_path)
    aplicar_schema.importar_diccionario.side_effect = RuntimeError(
        'fallo de importación')

    assert aplicar_schema.main(['--si-vacia']) == 1

    assert base.esquema_aplicado == 0
    assert base.esquemas == {'public'}
    assert base.objetos == {}
    assert base.commits == 0
    assert base.rollbacks == 1
    assert 'RuntimeError' in capsys.readouterr().out


@pytest.mark.parametrize('nombre', ['postgres', 'template0', 'template1'])
def test_rechaza_bases_reservadas(
        monkeypatch, tmp_path, capsys, nombre):
    base = BaseFalsa()
    preparar(monkeypatch, base, tmp_path)
    monkeypatch.setattr(aplicar_schema.settings, 'DB_NAME', nombre)

    assert aplicar_schema.main(['--si-vacia']) == 1

    assert base.consultas == []
    assert 'no permite la base configurada' in capsys.readouterr().out
