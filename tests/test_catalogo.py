"""Módulo de acceso a datos de transacciones y líneas bajo el esquema kina"""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Optional, List, Dict, Any
import logging
#--| Terceros
#--| Mis imports
from src.database.conexdb import gestionar_conexion
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('transacciones', 'transacciones.log')


## -- ## -- ## -- ## --| FUNCIONES|-- ## -- ## -- ## -- ##
#----| Existe ticket
def existe_ticket(hash_ticket: str) -> bool:
    """Comprueba si un ticket con el hash dado está registrado.

    Args:
        hash_ticket: Hash único del ticket.

    Returns:
        True si existe, False en caso contrario.
    """
    sql = 'SELECT 1 FROM kina.Transacciones WHERE hash_ticket = %s;'
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql, (hash_ticket,))
                return cursor.fetchone() is not None
    except Exception as e:
        logger.error('[EXISTE_TICKET] --> error: %s', e)
        raise


#----| Insertar transaccion
def insertar_transaccion(
    importe_total: float,
    id_establecimiento: int,
    id_categoria: Optional[int],
    tiene_ticket: bool,
    hash_ticket: str,
    origen: str,
) -> int:
    """Inserta una transacción y devuelve su id.

    Args:
        importe_total: Importe total del ticket o gasto.
        id_establecimiento: Identificador del establecimiento.
        id_categoria: Identificador de categoría o None.
        tiene_ticket: Indica si tiene ticket asociado.
        hash_ticket: Hash del ticket.
        origen: Origen del registro.

    Returns:
        Identificador de la transacción creada.
    """
    sql = """
        INSERT INTO kina.Transacciones
        (fecha_hora, id_establecimiento, id_categoria, importe_total,
         tiene_ticket, hash_ticket, origen)
        VALUES (NOW(), %s, %s, %s, %s, %s, %s)
        RETURNING id_transaccion;
    """
    params = (
        id_establecimiento,
        id_categoria,
        importe_total,
        tiene_ticket,
        hash_ticket,
        origen,
    )
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql, params)
                fila = cursor.fetchone()
                if fila is None:
                    raise RuntimeError('Fallo al obtener id_transaccion')
                return int(fila[0])
    except Exception as e:
        logger.error('[INSERTAR_TRANSACCION] --> error: %s', e)
        raise


#----| Insertar linea
def insertar_linea(
    id_transaccion: int,
    id_producto: Optional[int],
    id_alias: Optional[int],
    nombre_original_ticket: str,
    cantidad: float,
    unidad_medida: Optional[str],
    precio_unitario_medida: Optional[float],
    importe_linea: float,
) -> int:
    """Inserta una línea y devuelve su id.

    Args:
        id_transaccion: Identificador de la transacción padre.
        id_producto: Identificador de producto o None.
        id_alias: Identificador de alias o None.
        nombre_original_ticket: Nombre tal como aparece en el ticket.
        cantidad: Cantidad de la línea.
        unidad_medida: Unidad de medida o None.
        precio_unitario_medida: Precio por unidad de medida o None.
        importe_linea: Importe de la línea.

    Returns:
        Identificador de la línea creada.
    """
    sql = """
        INSERT INTO kina.Lineas_Ticket
        (id_transaccion, id_producto, id_alias, nombre_original_ticket,
         cantidad, unidad_medida, precio_unitario_medida, importe_linea)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id_linea;
    """
    params = (
        id_transaccion,
        id_producto,
        id_alias,
        nombre_original_ticket,
        cantidad,
        unidad_medida,
        precio_unitario_medida,
        importe_linea,
    )
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql, params)
                fila = cursor.fetchone()
                if fila is None:
                    raise RuntimeError('Fallo al obtener id_linea')
                return int(fila[0])
    except Exception as e:
        logger.error('[INSERTAR_LINEA] --> error: %s', e)
        raise


#----| Asignar producto a linea
def asignar_producto_a_linea(
    id_linea: int,
    id_producto: Optional[int],
    id_alias: Optional[int],
) -> bool:
    """Actualiza una línea asignando id_producto e id_alias.

    Args:
        id_linea: Identificador de la línea.
        id_producto: Identificador del producto o None.
        id_alias: Identificador del alias o None.

    Returns:
        True si la actualización se realizó correctamente.
    """
    sql = """
        UPDATE kina.Lineas_Ticket
        SET id_producto = %s, id_alias = %s
        WHERE id_linea = %s;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql, (id_producto, id_alias, id_linea))
                return True
    except Exception as e:
        logger.error('[ASIGNAR_PRODUCTO_LINEA] --> error: %s', e)
        raise


#----| Listar lineas sin producto
def listar_lineas_sin_producto(limite: int = 100) -> List[Dict[str, Any]]:
    """Devuelve líneas donde id_producto e id_alias son NULL.

    Args:
        limite: Número máximo de filas a devolver.

    Returns:
        Lista de diccionarios con los campos de la línea.
    """
    sql = """
        SELECT id_linea, id_transaccion, nombre_original_ticket, cantidad,
                unidad_medida, precio_unitario_medida, importe_linea
        FROM kina.Lineas_Ticket
        WHERE id_producto IS NULL AND id_alias IS NULL
        LIMIT %s;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql, (limite,))
                cols = [desc[0] for desc in (cursor.description or [])]
                if not cols:
                    return []
                return [dict(zip(cols, fila)) for fila in cursor.fetchall()]
    except Exception as e:
        logger.error('[LISTAR_LINEAS_SIN_PRODUCTO] --> error: %s', e)
        raise


#----| Obtener transacciones
def obtener_transacciones(
    fecha_desde: str,
    fecha_hasta: str,
    id_establecimiento: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Obtiene transacciones en rango de fechas, opcionalmente filtradas.

    Args:
        fecha_desde: Fecha inicial del rango.
        fecha_hasta: Fecha final del rango.
        id_establecimiento: Identificador del establecimiento o None.

    Returns:
        Lista de diccionarios con las transacciones.
    """
    sql = """
        SELECT id_transaccion, fecha_hora, id_establecimiento, id_categoria,
               importe_total, tiene_ticket, hash_ticket, origen
        FROM kina.Transacciones
        WHERE fecha_hora BETWEEN %s AND %s
    """
    params: List[Any] = [fecha_desde, fecha_hasta]
    if id_establecimiento is not None:
        sql += ' AND id_establecimiento = %s'
        params.append(id_establecimiento)
    sql += ';'
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql, tuple(params))
                cols = [desc[0] for desc in (cursor.description or [])]
                if not cols:
                    return []
                return [dict(zip(cols, fila)) for fila in cursor.fetchall()]
    except Exception as e:
        logger.error('[OBTENER_TRANSACCIONES] --> error: %s', e)
        raise