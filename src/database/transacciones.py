"""Módulo de acceso a datos de transacciones y líneas bajo el esquema `kina`."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import datetime
from typing import Optional, List, Dict, Any
import logging
from contextlib import contextmanager
#--| Mis imports
from src.database.conexdb import gestionar_conexion
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('sv-transacciones', 'transacciones.log')

## -- ## -- ## -- ## --| FUNCIONES|-- ## -- ## -- ## -- ##
#----| Helper: obtener cursor
@contextmanager
def _obtener_cursor(cursor: Optional[Any] = None):
    """
    Yield un cursor; si no se pasa uno, abre conexión y cursor.
    """
    if cursor is not None:
        yield cursor
    else:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cur:
                yield cur

#----| Existe ticket
def existe_ticket(hash_ticket: Optional[str]) -> bool:
    """Comprueba si un ticket con el hash dado está registrado.

    Returns:
        bool: True si existe, False en caso contrario.
    """

    sql = """SELECT 1 FROM kina.transacciones WHERE hash_ticket = %s;"""
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (hash_ticket,))
            fila = cur.fetchone()
            return fila is not None
    except Exception as e:
        logger.error('[EXISTE_TICKET] --> error: %s', e)
        raise

#----| Existe transacción por establecimiento, fecha e importe
def existe_transaccion(
        id_establecimiento: int,
        fecha_hora: Optional[datetime],
        importe_total: float) -> bool:
    """Comprueba si ya existe una transacción con los mismos datos del ticket.

    Args:
        id_establecimiento: Id del establecimiento.
        fecha_hora: Fecha y hora del ticket; si es None, usa la hora actual.
        importe_total: Importe total del ticket.
    Returns:
        True si existe una transacción coincidente.
    """
    sql = """
        SELECT 1
        FROM kina.transacciones
        WHERE id_establecimiento = %s
            AND fecha_hora = COALESCE(%s, NOW())
            AND importe_total = %s
        LIMIT 1;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (id_establecimiento, fecha_hora, importe_total))
            return cur.fetchone() is not None
    except Exception as e:
        logger.error('[EXISTE_TRANSACCION] --> error: %s', e)
        raise

#----| Insertar transaccion
def insertar_transaccion(importe_total: float, id_establecimiento: int,
                        id_categoria: Optional[int], tiene_ticket: bool,
                        hash_ticket: Optional[str], origen: str,
                        fecha_hora: Optional[datetime] = None,
                        estado: str = 'ok',
                        cursor: Optional[Any] = None,) -> int:
    """Inserta una transacción y devuelve su id.

    Si se proporciona `fecha_hora`, se usa ese valor; si es None, se usa NOW().
    Si `cursor` se provee, se reutiliza sin commit.
    """

    sql = """
        INSERT INTO kina.transacciones
        (fecha_hora, id_establecimiento, id_categoria, importe_total, estado, tiene_ticket, hash_ticket, origen)
        VALUES (COALESCE(%s, NOW()), %s, %s, %s, %s, %s, %s, %s)
        RETURNING id_transaccion;
    """
    try:
        with _obtener_cursor(cursor) as cur:
            cur.execute(sql, (fecha_hora, id_establecimiento, id_categoria, importe_total,
                                estado, tiene_ticket, hash_ticket, origen))
            fila = cur.fetchone()
            if fila is None:
                raise RuntimeError('Fallo al obtener id transaccion')
            id_trans = fila[0]
            return id_trans
    except Exception as e:
        logger.error('[INSERTAR_TRANSACCION] --> error: %s', e)
        raise

#----| Insertar linea
def insertar_linea(id_transaccion: int, id_producto: Optional[int], id_alias: Optional[int],
                    nombre_original_ticket: str, cantidad: float, unidad_medida: Optional[str],
                    precio_unitario_medida: Optional[float], importe_linea: float,
                    cursor: Optional[Any] = None, ) -> int:
    """Inserta una línea y devuelve su id.

    Si `cursor` se provee, se reutiliza sin commit.
    """
    sql = """
        INSERT INTO kina.lineas_ticket
        (id_transaccion, id_producto, id_alias, nombre_original_ticket, cantidad, unidad_medida, precio_unitario_medida, importe_linea)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id_linea;
    """
    try:
        with _obtener_cursor(cursor) as cur:
            cur.execute(
                sql,
                (id_transaccion, id_producto, id_alias, nombre_original_ticket,
                    cantidad, unidad_medida, precio_unitario_medida, importe_linea))
            fila = cur.fetchone()
            if fila is None:
                raise RuntimeError('Fallo al obtener id linea')
            id_linea = fila[0]
            return id_linea
    except Exception as e:
        logger.error('[INSERTAR_LINEA] --> error: %s', e)
        raise

#----| Asignar producto a linea
def asignar_producto_a_linea( id_linea: int, id_producto: Optional[int],
                        id_alias: Optional[int], cursor: Optional[Any] = None ) -> bool:
    """Actualiza una línea asignando id_producto e id_alias.

    Si `cursor` se provee, se reutiliza sin commit.
    """

    sql = """
        UPDATE kina.lineas_ticket
        SET id_producto = %s, id_alias = %s
        WHERE id_linea = %s;
    """
    try:
        with _obtener_cursor(cursor) as cur:
            cur.execute(sql, (id_producto, id_alias, id_linea))
            return cur.rowcount > 0
    except Exception as e:
        logger.error('[ASIGNAR_PRODUCTO_LINEA] --> error: %s', e)
        raise

#----| Obtener transacciones entre fechas
def obtener_transacciones(fecha_desde: str, fecha_hasta: str,
                        id_establecimiento: Optional[int] = None) -> List[Dict[str, Any]]:
    """Obtiene transacciones en rango de fechas, opcionalmente filtrado por establecimiento.

    Returns:
        List[Dict]: Lista de transacciones.
    """
    base_sql = """
        SELECT id_transaccion, fecha_hora, id_establecimiento, id_categoria, importe_total, tiene_ticket, hash_ticket, origen
        FROM kina.transacciones
        WHERE fecha_hora >= %s AND fecha_hora < %s
    """
    params: List[Any] = [fecha_desde, fecha_hasta]
    if id_establecimiento is not None:
        base_sql += ' AND id_establecimiento = %s'
        params.append(id_establecimiento)
    base_sql += ' ORDER BY fecha_hora DESC'
    try:
        with _obtener_cursor() as cur:
            cur.execute(base_sql, tuple(params))
            if cur.description is None:
                return []
            cols = [desc[0] for desc in cur.description]
            resultados = [dict(zip(cols, fila)) for fila in cur.fetchall()]
            return resultados
    except Exception as e:
        logger.error('[OBTENER_TRANSACCIONES] --> error: %s', e)
        raise


#----| Listar transacciones para revisar
def listar_transacciones_revisar(limite: int = 50) -> List[Dict[str, Any]]:
    """Devuelve transacciones marcadas para revisión manual."""
    sql = """
        SELECT t.id_transaccion, t.fecha_hora, t.importe_total,
                e.nombre AS nombre_establecimiento
        FROM kina.transacciones t
        LEFT JOIN kina.establecimientos e
            ON t.id_establecimiento = e.id_establecimiento
        WHERE t.estado = 'revisar'
        ORDER BY t.fecha_hora DESC
        LIMIT %s;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (limite,))
            if cur.description is None:
                return []
            cols = [desc[0] for desc in cur.description]
            resultados = [dict(zip(cols, fila)) for fila in cur.fetchall()]
            return resultados
    except Exception as e:
        logger.error('[LISTAR_TRANSACCIONES_REVISAR] --> error: %s', e)
        raise


#----| Listar líneas pendientes (sin producto asignado)
def listar_lineas_pendientes(limite: int = 200) -> List[Dict[str, Any]]:
    """Devuelve líneas sin id_producto, con id_establecimiento de la transacción.

    Returns:
        List[Dict]: Lista con id_linea, nombre_original_ticket, cantidad,
                    unidad_medida, importe_linea, id_establecimiento.
    """
    sql = """
        SELECT lt.id_linea, lt.nombre_original_ticket, lt.cantidad, lt.unidad_medida,
                lt.importe_linea, t.id_establecimiento
        FROM kina.lineas_ticket lt
        JOIN kina.transacciones t ON lt.id_transaccion = t.id_transaccion
        WHERE lt.id_producto IS NULL
        ORDER BY lt.id_linea
        LIMIT %s;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (limite,))
            if cur.description is None:
                return []
            cols = [desc[0] for desc in cur.description]
            resultados = [dict(zip(cols, fila)) for fila in cur.fetchall()]
            return resultados
    except Exception as e:
        logger.error('[LISTAR_LINEAS_PENDIENTES] --> error: %s', e)
        raise


#----| Asignar producto a múltiples líneas
def asignar_producto_a_lineas(ids_lineas: List[int], id_producto: int,
                                id_alias: Optional[int],
                                cursor: Optional[Any] = None) -> int:
    """Actualiza múltiples líneas asignando id_producto e id_alias.

    Args:
        ids_lineas: Lista de ids de línea a actualizar.
        id_producto: Id del producto a asignar.
        id_alias: Id del alias (puede ser None).
        cursor: Cursor opcional para reutilizar transacción.
    Returns:
        int: Número de filas modificadas.
    """
    if not ids_lineas:
        return 0
    sql = """
        UPDATE kina.lineas_ticket
        SET id_producto = %s, id_alias = %s
        WHERE id_linea = ANY(%s);
    """
    try:
        with _obtener_cursor(cursor) as cur:
            cur.execute(sql, (id_producto, id_alias, ids_lineas))
            return cur.rowcount
    except Exception as e:
        logger.error('[ASIGNAR_PRODUCTO_A_LINEAS] --> error: %s', e)
        raise