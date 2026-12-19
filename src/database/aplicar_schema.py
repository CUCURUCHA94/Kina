"""Aplica el esquema SQL de Kina a la base de datos configurada"""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import argparse
import logging
import os
import sys
from typing import Any, Optional
#--| Mis imports
from config.settings import settings
from src.database.conexdb import ejecutar_archivo_sql, gestionar_conexion
from src.database.importar_diccionario import (
    DiccionarioInvalidoError,
    importar_diccionario,
)
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('aplicar-schema', 'schema.log')


## -- ## -- ## -- ## --| CATALOGO ESPERADO|-- ## -- ## -- ## -- ##
OBJETOS_ESPERADOS: dict[tuple[str, str], tuple[str, frozenset[str]]] = {
    ('logs', 'logs'): (
        'r', frozenset((
            'id_log', 'fecha_creacion', 'nivel', 'modulo', 'mensaje',
        )),
    ),
    ('logs', 'logs_id_log_seq'): ('S', frozenset()),
    ('kina', 'categorias'): (
        'r', frozenset(('id_categoria', 'nombre')),
    ),
    ('kina', 'categorias_id_categoria_seq'): ('S', frozenset()),
    ('kina', 'establecimientos'): (
        'r', frozenset(('id_establecimiento', 'nombre', 'tipo')),
    ),
    ('kina', 'establecimientos_id_establecimiento_seq'): (
        'S', frozenset(),
    ),
    ('kina', 'productos'): (
        'r', frozenset((
            'id_producto', 'nombre_estandar', 'id_categoria', 'verificado',
            'unidad_base',
        )),
    ),
    ('kina', 'productos_id_producto_seq'): ('S', frozenset()),
    ('kina', 'alias_productos'): (
        'r', frozenset((
            'id_alias', 'id_producto', 'id_establecimiento', 'alias',
            'origen', 'confianza', 'verificado', 'formato_modo',
            'formato_cantidad', 'formato_unidad', 'fecha_creacion',
            'fecha_verificacion',
        )),
    ),
    ('kina', 'alias_productos_id_alias_seq'): ('S', frozenset()),
    ('kina', 'transacciones'): (
        'r', frozenset((
            'id_transaccion', 'fecha_hora', 'id_establecimiento',
            'id_categoria', 'importe_total', 'estado', 'tiene_ticket',
            'hash_ticket', 'origen',
        )),
    ),
    ('kina', 'transacciones_id_transaccion_seq'): ('S', frozenset()),
    ('kina', 'tickets_pendientes'): (
        'r', frozenset((
            'id_pendiente', 'telegram_file_id', 'chat_id', 'message_id',
            'estado', 'intentos', 'error', 'fecha_forzada',
            'id_transaccion', 'fecha_creacion',
        )),
    ),
    ('kina', 'tickets_pendientes_id_pendiente_seq'): ('S', frozenset()),
    ('kina', 'lineas_ticket'): (
        'r', frozenset((
            'id_linea', 'id_transaccion', 'id_producto', 'id_alias',
            'nombre_original_ticket', 'cantidad', 'unidad_medida',
            'precio_unitario_medida', 'importe_linea', 'cantidad_medida',
            'unidad_base', 'precio_por_base', 'medida_descartada',
        )),
    ),
    ('kina', 'lineas_ticket_id_linea_seq'): ('S', frozenset()),
    ('kina', 'v_ultimo_precio'): (
        'v', frozenset((
            'id_producto', 'id_establecimiento', 'precio_unitario_medida',
            'unidad_medida', 'fecha_hora',
        )),
    ),
    ('kina', 'v_precio_por_base'): (
        'v', frozenset((
            'id_producto', 'nombre_estandar', 'id_establecimiento',
            'establecimiento', 'fecha_hora', 'precio_por_base',
            'unidad_base', 'cantidad_medida',
        )),
    ),
}
ESQUEMAS_ESPERADOS: frozenset[str] = frozenset(('kina', 'logs'))
ESQUEMAS_PERMITIDOS: frozenset[str] = frozenset(('public', 'kina', 'logs'))
BLOQUEO_INICIALIZACION: tuple[int, int] = (1263096130, 1)


## -- ## -- ## -- ## --| ERRORES|-- ## -- ## -- ## -- ##
class EsquemaIncompatibleError(RuntimeError):
    """Indica que la base no está vacía ni preparada para Kina."""

    def __init__(self, impedimentos: list[str]) -> None:
        self.impedimentos = impedimentos
        super().__init__('; '.join(impedimentos))


class ConfiguracionInicializacionError(ValueError):
    """Indica que falta una configuración segura para inicializar."""


## -- ## -- ## -- ## --| FUNCIONES|-- ## -- ## -- ## -- ##

#----| Leer el catálogo de objetos de la aplicación
def _leer_catalogo(
        cursor: Any) -> tuple[set[str], dict[tuple[str, str], tuple[str, set[str]]]]:
    cursor.execute(
        """
        SELECT nspname
        FROM pg_catalog.pg_namespace
        WHERE nspname NOT IN ('pg_catalog', 'information_schema')
            AND nspname NOT LIKE 'pg_toast%'
            AND nspname NOT LIKE 'pg_temp_%';
        """
    )
    esquemas = {fila[0] for fila in cursor.fetchall()}
    cursor.execute(
        """
        SELECT n.nspname, c.relname, c.relkind, a.attname
        FROM pg_catalog.pg_class AS c
        JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
        LEFT JOIN pg_catalog.pg_attribute AS a
            ON a.attrelid = c.oid
            AND a.attnum > 0
            AND NOT a.attisdropped
        WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
            AND n.nspname NOT LIKE 'pg_toast%'
            AND n.nspname NOT LIKE 'pg_temp_%'
            AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S')
        ORDER BY n.nspname, c.relname, a.attnum;
        """
    )
    objetos: dict[tuple[str, str], tuple[str, set[str]]] = {}
    for esquema, nombre, tipo, columna in cursor.fetchall():
        clave = (esquema, nombre)
        if clave not in objetos:
            objetos[clave] = (tipo, set())
        if columna is not None:
            objetos[clave][1].add(columna)
    return esquemas, objetos


#----| Comprobar si el catálogo está preparado o vacío
def _estado_catalogo(
        cursor: Any) -> tuple[bool, bool, list[str]]:
    esquemas, objetos = _leer_catalogo(cursor)
    if not objetos and esquemas.issubset({'public'}):
        return False, True, []

    impedimentos: list[str] = []
    for esquema in sorted(esquemas - ESQUEMAS_PERMITIDOS):
        impedimentos.append(f'esquema ajeno {esquema}')
    for esquema in sorted(ESQUEMAS_ESPERADOS - esquemas):
        impedimentos.append(f'falta el esquema {esquema}')

    objetos_ajenos = sorted(set(objetos) - set(OBJETOS_ESPERADOS))
    for esquema, nombre in objetos_ajenos[:10]:
        impedimentos.append(f'objeto ajeno {esquema}.{nombre}')
    if len(objetos_ajenos) > 10:
        impedimentos.append(
            f'y {len(objetos_ajenos) - 10} objetos ajenos más')

    for clave, (tipo_esperado, columnas_esperadas) in (
            OBJETOS_ESPERADOS.items()):
        existente = objetos.get(clave)
        nombre_objeto = '.'.join(clave)
        if existente is None:
            impedimentos.append(f'falta el objeto {nombre_objeto}')
            continue
        tipo, columnas = existente
        if tipo != tipo_esperado:
            impedimentos.append(
                f'{nombre_objeto} tiene un tipo incompatible')
            continue
        columnas_faltantes = sorted(columnas_esperadas - columnas)
        if columnas_faltantes:
            impedimentos.append(
                f'{nombre_objeto} no contiene columnas requeridas: '
                f'{", ".join(columnas_faltantes)}')

    preparado = not impedimentos
    return preparado, False, impedimentos


#----| Inicializar solo una base de aplicación vacía
def _inicializar_si_vacia() -> str:
    host_explicito = os.getenv('DB_HOST')
    nombre_explicito = os.getenv('DB_NAME')
    if not host_explicito or not host_explicito.strip():
        raise ConfiguracionInicializacionError(
            'DB_HOST debe estar configurado explícitamente.')
    if not nombre_explicito or not nombre_explicito.strip():
        raise ConfiguracionInicializacionError(
            'DB_NAME debe estar configurado explícitamente.')
    if settings.DB_NAME.strip().casefold() in {
            'postgres', 'template0', 'template1'}:
        raise ConfiguracionInicializacionError(
            'La inicialización automática no permite la base configurada.')

    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            preparado, vacio, impedimentos = _estado_catalogo(cursor)
            if preparado:
                return 'lista'
            if not vacio:
                raise EsquemaIncompatibleError(impedimentos)

            cursor.execute(
                'SELECT pg_catalog.pg_advisory_xact_lock(%s, %s);',
                BLOQUEO_INICIALIZACION,
            )
            preparado, vacio, impedimentos = _estado_catalogo(cursor)
            if preparado:
                return 'lista'
            if not vacio:
                raise EsquemaIncompatibleError(impedimentos)

            ruta_schema = settings.DATOS_DIR / 'schema.sql'
            cursor.execute(ruta_schema.read_text(encoding='utf-8'))
            importar_diccionario(cursor=cursor, registrar=False)
    return 'inicializada'


#----| Informar el resultado del modo de arranque automático
def _ejecutar_si_vacia() -> int:
    try:
        estado = _inicializar_si_vacia()
    except EsquemaIncompatibleError as error:
        sys.stdout.write(
            'ERROR: la base no está vacía ni preparada para Kina: '
            + '; '.join(error.impedimentos)
            + '\n')
        sys.stdout.flush()
        return 1
    except DiccionarioInvalidoError as error:
        sys.stdout.write(
            f'ERROR: el diccionario no es válido: {error}\n')
        sys.stdout.flush()
        return 1
    except ConfiguracionInicializacionError as error:
        sys.stdout.write(f'ERROR: {error}\n')
        sys.stdout.flush()
        return 1
    except Exception as error:
        sys.stdout.write(
            'ERROR: no se pudo preparar la base de datos ('
            f'{type(error).__name__}).\n')
        sys.stdout.flush()
        return 1

    if estado == 'lista':
        mensaje = 'Esquema de Kina listo; inicialización omitida.'
    else:
        mensaje = 'Base de Kina inicializada correctamente.'
    sys.stdout.write(mensaje + '\n')
    sys.stdout.flush()
    return 0


#----| Aplicar esquema SQL
def main(argumentos: Optional[list[str]] = None) -> int:
    """Aplica el esquema y carga la semilla, salvo que se indique lo contrario."""
    parser = argparse.ArgumentParser()
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument(
        '--sin-diccionario',
        action='store_true',
        help='Aplica solo el esquema, sin cargar el diccionario inicial.',
    )
    grupo.add_argument(
        '--si-vacia',
        action='store_true',
        help='Inicializa solo una base de aplicación vacía.',
    )
    opciones = parser.parse_args(argumentos)

    if opciones.si_vacia:
        return _ejecutar_si_vacia()

    try:
        ejecutar_archivo_sql(settings.DATOS_DIR / 'schema.sql')
    except Exception as error:
        logger.error(
            '[SCHEMA] --> no se pudo aplicar el esquema: %s',
            type(error).__name__,)
        return 1

    logger.info('[SCHEMA] --> esquema aplicado correctamente')
    if opciones.sin_diccionario:
        logger.info(
            '[DICCIONARIO] --> carga omitida; ruta: %s; añadidos: 0; '
            'existentes: 0; conflictos: 0.',
            settings.DATOS_DIR / 'diccionario_alias.csv',
        )
        return 0

    try:
        importar_diccionario()
    except DiccionarioInvalidoError as error:
        logger.error(
            '[DICCIONARIO] --> CSV inválido en %s: %s',
            settings.DATOS_DIR / 'diccionario_alias.csv',
            error,
        )
        return 1
    except Exception as error:
        logger.error(
            '[DICCIONARIO] --> no se pudo cargar el CSV: %s',
            type(error).__name__,)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
