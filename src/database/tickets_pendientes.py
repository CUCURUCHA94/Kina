"""Acceso a datos para tickets pendientes de procesamiento"""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date
import logging
from typing import Any, Dict, List, Optional
#--| Mis imports
from src.database.conexdb import gestionar_conexion
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado(
    'db-tk_pendientes', 'tickets_pendientes.log',)


## -- ## -- ## -- ## --| HELPERS|-- ## -- ## -- ## -- ##

#----| Actualizar estado de ticket pendiente
def _actualizar_estado(id_pendiente: int, sql: str, operacion: str,
        parametros: tuple[Any, ...] | None = None) -> None:
    """Ejecuta una actualización de estado y valida que el registro exista.

    Args:
        id_pendiente: Identificador del ticket pendiente.
        sql: Sentencia SQL de actualización.
        operacion: Etiqueta de operación para el registro de errores.
        parametros: Tupla opcional de parámetros SQL.
    """
    valores = parametros or (id_pendiente,)
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql, valores)
                if cursor.rowcount == 0:
                    raise ValueError(
                        f'No existe el ticket pendiente {id_pendiente}')
    except Exception as error:
        logger.error('[%s] --> error: %s', operacion, error)
        raise


## -- ## -- ## -- ## --| TICKETS PENDIENTES|-- ## -- ## -- ## -- ##

#----| Crear ticket pendiente
def crear_pendiente(file_id: str,  chat_id: int,
        message_id: int, fecha_forzada: date | None = None) -> int:
    """Crea un ticket pendiente y devuelve su identificador.

    Args:
        file_id: Identificador del archivo en Telegram.
        chat_id: Identificador del chat de origen.
        message_id: Identificador del mensaje con la foto.
        fecha_forzada: Fecha opcional indicada manualmente.
    Returns:
        Identificador del ticket pendiente creado.
    """
    sql = """
        INSERT INTO kina.Tickets_Pendientes
            (telegram_file_id, chat_id, message_id, fecha_forzada, estado,
                intentos)
        VALUES (%s, %s, %s, %s, 'pendiente', 0)
        RETURNING id_pendiente;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(
                    sql, (file_id, chat_id, message_id, fecha_forzada))
                fila = cursor.fetchone()
                if fila is None:
                    raise RuntimeError(
                        'Fallo al obtener id del ticket pendiente',)
                return int(fila[0])
    except Exception as error:
        logger.error('[CREAR_PENDIENTE] --> error: %s', error)
        raise


#----| Marcar ticket en procesando
def marcar_procesando(id_pendiente: int) -> None:
    """Marca un ticket pendiente como actualmente procesándose.

    Args:
        id_pendiente: Identificador del ticket pendiente.
    """
    _actualizar_estado(
        id_pendiente,
        """
        UPDATE kina.Tickets_Pendientes
        SET estado = 'procesando'
        WHERE id_pendiente = %s;
        """,
        'MARCAR_PROCESANDO',
    )


#----| Marcar ticket como procesado
def marcar_procesado(
        id_pendiente: int,
        id_transaccion: int | None) -> None:
    """Marca un ticket como procesado y guarda la transacción asociada.

    Args:
        id_pendiente: Identificador del ticket pendiente.
        id_transaccion: Id de la transacción asociada o None.
    """
    _actualizar_estado(
        id_pendiente,
        """
        UPDATE kina.Tickets_Pendientes
        SET estado = 'procesado', id_transaccion = %s, error = NULL
        WHERE id_pendiente = %s;
        """,
        'MARCAR_PROCESADO',
        (id_transaccion, id_pendiente),
    )


#----| Marcar ticket con error
def marcar_error(id_pendiente: int, error: str) -> None:
    """Marca un ticket como fallido e incrementa su contador de intentos.

    Args:
        id_pendiente: Identificador del ticket pendiente.
        error: Descripción del fallo ocurrido.
    """
    _actualizar_estado(
        id_pendiente,
        """
        UPDATE kina.Tickets_Pendientes
        SET estado = 'error', error = %s, intentos = intentos + 1
        WHERE id_pendiente = %s;
        """,
        'MARCAR_ERROR',
        (error, id_pendiente),
    )


#----| Recuperar tickets en procesando al arrancar
def recuperar_procesando() -> int:
    """Devuelve a pendiente los tickets que quedaron en procesando.

    Returns:
        Número de tickets devueltos a pendiente.
    """
    sql = """
        UPDATE kina.Tickets_Pendientes
        SET estado = 'pendiente'
        WHERE estado = 'procesando';
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql)
                return cursor.rowcount
    except Exception as error:
        logger.error('[RECUPERAR_PROCESANDO] --> error: %s', error)
        raise


#----| Listar tickets reintentables
def listar_reintentables(max_intentos: int = 12) -> List[Dict[str, Any]]:
    """Lista tickets pendientes o fallidos que aún pueden reintentarse.

    Args:
        max_intentos: Límite máximo de intentos permitidos.
    Returns:
        Lista de diccionarios con los tickets reintentables.
    """
    sql = """
        SELECT *
        FROM kina.Tickets_Pendientes
        WHERE estado IN ('pendiente', 'error')
            AND intentos < %s
        ORDER BY id_pendiente;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql, (max_intentos,))
                if cursor.description is None:
                    return []
                columnas = [descripcion[0] for descripcion in cursor.description]
                return [
                    dict(zip(columnas, fila))
                    for fila in cursor.fetchall()
                ]
    except Exception as error:
        logger.error('[LISTAR_REINTENTABLES] --> error: %s', error)
        raise


#----| Obtener ticket pendiente
def obtener_pendiente(id_pendiente: int) -> Optional[Dict[str, Any]]:
    """Obtiene los datos de un ticket pendiente por su identificador.

    Args:
        id_pendiente: Identificador del ticket pendiente.
    Returns:
        Diccionario con los datos del ticket o None si no existe.
    """
    sql = """
        SELECT *
        FROM kina.Tickets_Pendientes
        WHERE id_pendiente = %s;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql, (id_pendiente,))
                fila = cursor.fetchone()
                if fila is None or cursor.description is None:
                    return None
                columnas = [descripcion[0] for descripcion in cursor.description]
                return dict(zip(columnas, fila))
    except Exception as error:
        logger.error('[OBTENER_PENDIENTE] --> error: %s', error)
        raise
