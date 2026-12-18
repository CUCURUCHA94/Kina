"""Módulo de acceso a datos de establecimientos bajo el esquema `kina`."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Optional
import logging
#--| Mis imports
from src.database.conexdb import gestionar_conexion
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('db-establecimiento', 'establecimientos.log')


## -- ## -- ## -- ## --| FUNCIONES|-- ## -- ## -- ## -- ##
#----| Insertar establecimiento
def insertar_establecimiento(nombre: str, tipo: str) -> Optional[int]:
    """Inserta un establecimiento; si ya existe devuelve su id.

    Args:
        nombre: Nombre del establecimiento.
        tipo: Tipo de negocio.
    Returns:
        int|None: Id del establecimiento o None si falla.
    """
    nombre_normalizado: str = nombre.strip().lower()
    if not nombre_normalizado or not tipo:
        logger.warning('[ESTABLECIMIENTO] --> Datos incompletos')
        return None
    sql_insert = """
        INSERT INTO kina.establecimientos (nombre, tipo)
        VALUES (%s, %s)
        ON CONFLICT (nombre) DO NOTHING
        RETURNING id_establecimiento;
    """
    sql_select = """
        SELECT id_establecimiento FROM kina.establecimientos WHERE nombre = %s;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql_insert, (nombre_normalizado, tipo))
                fila = cursor.fetchone()
                if fila is None:
                    cursor.execute(sql_select, (nombre_normalizado,))
                    fila = cursor.fetchone()
                if fila is None:
                    logger.error('[ESTABLECIMIENTO] --> ID del establecimiento no devuelto')
                    raise RuntimeError('Fallo al obtener id establecimiento')
                return fila[0]
    except Exception as e:
        logger.error('[ESTABLECIMIENTO] --> Error al insertar: %s', e)
        raise

#----| Buscar establecimiento por nombre
def buscar_establecimiento_por_nombre(nombre: str) -> Optional[int]:
    """Busca el id de un establecimiento a partir de su nombre.

    Args:
        nombre: Nombre del establecimiento.
    Returns:
        int|None: Id del establecimiento o None si no existe.
    """
    nombre_normalizado: str = nombre.strip().lower()
    if not nombre_normalizado:
        return None
    sql = """
        SELECT id_establecimiento FROM kina.establecimientos WHERE nombre = %s;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql, (nombre_normalizado,))
                fila = cursor.fetchone()
                return fila[0] if fila else None
    except Exception as e:
        logger.error('[ESTABLECIMIENTO] --> Error al buscar el establecimiento: %s', e)
        raise
