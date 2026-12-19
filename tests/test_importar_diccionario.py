import csv
from contextlib import contextmanager
from copy import deepcopy
from decimal import Decimal
from unittest.mock import Mock, patch

import pytest

from src.database import aplicar_schema, importar_diccionario as importador


class CursorFalso:
    def __init__(self, base):
        self.base = base
        self.resultado = None
        self.resultados = []
        self.consultas = []

    def __enter__(self):
        return self

    def __exit__(self, tipo, valor, traza):
        return False

    def execute(self, consulta, parametros=None):
        sql = ' '.join(consulta.lower().split())
        self.consultas.append((sql, parametros))
        self.base.consultas.append((sql, parametros))
        self.resultado = None
        self.resultados = []

        if sql.startswith('select id_producto, unidad_base from kina.productos'):
            producto = self.base.productos.get(parametros[0].casefold())
            if producto is not None:
                self.resultado = (producto['id'], producto['unidad_base'])
        elif sql.startswith('select id_establecimiento from kina.establecimientos'):
            id_establecimiento = self.base.establecimientos.get(parametros[0])
            if id_establecimiento is not None:
                self.resultado = (id_establecimiento,)
        elif sql.startswith('select id_producto, formato_modo, formato_cantidad'):
            alias, id_establecimiento = parametros
            self.resultados = [
                (
                    fila['id_producto'],
                    fila['formato_modo'],
                    fila['formato_cantidad'],
                    fila['formato_unidad'],
                )
                for fila in self.base.aliases
                if fila['alias'] == alias
                and fila['id_establecimiento'] == id_establecimiento
            ]
        elif sql.startswith('insert into kina.productos'):
            nombre, unidad_base = parametros
            id_producto = self.base.siguiente_id_producto
            self.base.siguiente_id_producto += 1
            self.base.productos[nombre.casefold()] = {
                'id': id_producto,
                'nombre': nombre,
                'unidad_base': unidad_base,
                'verificado': True,
            }
            self.resultado = (id_producto,)
        elif sql.startswith('insert into kina.establecimientos'):
            nombre = parametros[0]
            id_establecimiento = self.base.siguiente_id_establecimiento
            self.base.siguiente_id_establecimiento += 1
            self.base.establecimientos[nombre] = id_establecimiento
            self.resultado = (id_establecimiento,)
        elif sql.startswith('insert into kina.alias_productos'):
            (
                id_producto,
                id_establecimiento,
                alias,
                origen,
                formato_modo,
                formato_cantidad,
                formato_unidad,
            ) = parametros
            self.base.aliases.append({
                'id_producto': id_producto,
                'id_establecimiento': id_establecimiento,
                'alias': alias,
                'origen': origen,
                'verificado': True,
                'formato_modo': formato_modo,
                'formato_cantidad': formato_cantidad,
                'formato_unidad': formato_unidad,
            })
        else:
            raise AssertionError(f'Consulta no contemplada: {sql}')

    def fetchone(self):
        return self.resultado

    def fetchall(self):
        return self.resultados


class ConexionFalsa:
    def __init__(self, base):
        self.base = base

    def cursor(self):
        return CursorFalso(self.base)


class BaseFalsa:
    def __init__(self):
        self.productos = {}
        self.establecimientos = {}
        self.aliases = []
        self.siguiente_id_producto = 1
        self.siguiente_id_establecimiento = 1
        self.conexiones = 0
        self.consultas = []

    @contextmanager
    def gestionar_conexion(self):
        estado = deepcopy((
            self.productos,
            self.establecimientos,
            self.aliases,
            self.siguiente_id_producto,
            self.siguiente_id_establecimiento,
        ))
        self.conexiones += 1
        try:
            yield ConexionFalsa(self)
        except Exception:
            (
                self.productos,
                self.establecimientos,
                self.aliases,
                self.siguiente_id_producto,
                self.siguiente_id_establecimiento,
            ) = estado
            raise


def preparar_importador(monkeypatch, tmp_path, base):
    logger_falso = Mock()
    monkeypatch.setattr(importador.settings, 'DATOS_DIR', tmp_path)
    monkeypatch.setattr(
        importador, 'gestionar_conexion', base.gestionar_conexion,
    )
    monkeypatch.setattr(importador, 'logger', logger_falso)
    return logger_falso


def escribir_csv(ruta, filas, cabecera=None):
    with ruta.open('w', encoding='utf-8', newline='') as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(cabecera or importador.CABECERA)
        escritor.writerows(filas)


def test_primera_carga_y_segunda_sin_duplicados_con_tienda_vacia(
        monkeypatch, tmp_path):
    filas = [
        [
            'Café', 'kg', 'Café 250 g', 'Mercado Central',
            'fijo', '0.250', 'kg',
        ],
        ['Café', 'kg', 'Café bolsa', '', 'variable', '', ''],
    ]
    escribir_csv(tmp_path / 'diccionario_alias.csv', filas)
    base = BaseFalsa()
    logger_falso = preparar_importador(monkeypatch, tmp_path, base)

    primera = importador.importar_diccionario()
    segunda = importador.importar_diccionario()

    assert (primera.anadidos, primera.existentes, primera.conflictos) == (2, 0, 0)
    assert (segunda.anadidos, segunda.existentes, segunda.conflictos) == (0, 2, 0)
    assert len(base.productos) == 1
    assert len(base.establecimientos) == 1
    assert len(base.aliases) == 2
    assert base.aliases[1]['id_establecimiento'] is None
    assert all(fila['verificado'] is True for fila in base.productos.values())
    assert all(fila['verificado'] is True for fila in base.aliases)
    assert base.aliases[0]['origen'] == 'manual'
    assert any(
        'is not distinct from %s' in consulta
        for consulta, _ in base.consultas
    )
    logger_falso.info.assert_called()


def test_conflicto_conserva_alias_local_y_no_inserta_producto(
        monkeypatch, tmp_path):
    escribir_csv(
        tmp_path / 'diccionario_alias.csv',
        [['Leche', 'l', 'Leche', '', 'fijo', '1', 'l']],
    )
    base = BaseFalsa()
    base.productos['producto local'] = {
        'id': 1,
        'nombre': 'Producto local',
        'unidad_base': 'kg',
        'verificado': False,
    }
    alias_local = {
        'id_producto': 1,
        'id_establecimiento': None,
        'alias': 'Leche',
        'origen': 'manual',
        'verificado': False,
        'formato_modo': 'variable',
        'formato_cantidad': None,
        'formato_unidad': None,
    }
    base.aliases.append(deepcopy(alias_local))
    preparar_importador(monkeypatch, tmp_path, base)

    resumen = importador.importar_diccionario()

    assert (resumen.anadidos, resumen.existentes, resumen.conflictos) == (0, 0, 1)
    assert list(base.productos) == ['producto local']
    assert base.productos['producto local']['verificado'] is False
    assert base.aliases == [alias_local]


def test_rechaza_alias_asignado_a_productos_distintos_sin_transaccion(
        monkeypatch, tmp_path):
    escribir_csv(
        tmp_path / 'diccionario_alias.csv',
        [
            ['Manzana', 'kg', 'Oferta', '', 'fijo', '1', 'kg'],
            ['Pera', 'kg', 'Oferta', '', 'fijo', '1', 'kg'],
        ],
    )
    base = BaseFalsa()
    preparar_importador(monkeypatch, tmp_path, base)

    with pytest.raises(importador.DiccionarioInvalidoError):
        importador.importar_diccionario()

    assert base.conexiones == 0
    assert base.productos == {}
    assert base.aliases == []


def test_csv_ausente_no_abre_conexion_e_indica_que_no_hay_semilla(
        monkeypatch, tmp_path):
    base = BaseFalsa()
    logger_falso = preparar_importador(monkeypatch, tmp_path, base)

    resumen = importador.importar_diccionario()

    assert resumen.cargado is False
    assert (resumen.anadidos, resumen.existentes, resumen.conflictos) == (0, 0, 0)
    assert base.conexiones == 0
    assert logger_falso.info.call_args.args[2] == (
        tmp_path / 'diccionario_alias.csv'
    )
    assert 'No se cargó ninguna semilla' in str(logger_falso.info.call_args)


def test_cabecera_invalida_no_abre_conexion(monkeypatch, tmp_path):
    escribir_csv(
        tmp_path / 'diccionario_alias.csv',
        [['Café', 'kg', 'Café', '', '', '', '']],
        cabecera=('alias', 'producto'),
    )
    base = BaseFalsa()
    preparar_importador(monkeypatch, tmp_path, base)

    with pytest.raises(importador.DiccionarioInvalidoError):
        importador.importar_diccionario()

    assert base.conexiones == 0


def test_aplicar_schema_carga_despues_del_esquema(monkeypatch):
    llamadas = []
    monkeypatch.setattr(aplicar_schema, 'logger', Mock())
    monkeypatch.setattr(
        aplicar_schema,
        'ejecutar_archivo_sql',
        lambda ruta: llamadas.append(('schema', ruta.name)),
    )
    monkeypatch.setattr(
        aplicar_schema,
        'importar_diccionario',
        lambda: llamadas.append(('diccionario',)),
    )

    assert aplicar_schema.main([]) == 0
    assert llamadas == [('schema', 'schema.sql'), ('diccionario',)]


def test_argumento_sin_diccionario_solo_aplica_schema(monkeypatch):
    ejecutar_schema = Mock()
    importar = Mock()
    monkeypatch.setattr(aplicar_schema, 'logger', Mock())
    monkeypatch.setattr(aplicar_schema, 'ejecutar_archivo_sql', ejecutar_schema)
    monkeypatch.setattr(aplicar_schema, 'importar_diccionario', importar)

    assert aplicar_schema.main(['--sin-diccionario']) == 0

    ejecutar_schema.assert_called_once()
    importar.assert_not_called()
