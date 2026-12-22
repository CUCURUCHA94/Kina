"""Módulo de acceso a datos de transacciones y líneas bajo el esquema `kina`."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import datetime
from decimal import Decimal
from typing import Optional, List, Dict, Any
import logging
from contextlib import contextmanager
#--| Mis imports
from src.database.catalogo import obtener_formato_alias
from src.database.conexdb import gestionar_conexion
from src.servicios.medidas import calcular_medida, convertir_a_base
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('db-transacciones', 'transacciones.log')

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

#----| Obtener id de transacción por hash
def obtener_id_transaccion_por_hash(
        hash_ticket: Optional[str]) -> Optional[int]:
    """Devuelve el id_transaccion si existe un ticket con el hash dado."""
    if not hash_ticket:
        return None
    sql = """
        SELECT id_transaccion
        FROM kina.transacciones
        WHERE hash_ticket = %s
        LIMIT 1;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (hash_ticket,))
            fila = cur.fetchone()
            return int(fila[0]) if fila is not None else None
    except Exception as e:
        logger.error('[OBTENER_ID_TRANSACCION_HASH] --> error: %s', e)
        raise

#----| Existe transacción por establecimiento, fecha e importe
def existe_transaccion(
        id_establecimiento: Optional[int],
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
def insertar_transaccion(importe_total: float, id_establecimiento: Optional[int],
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
        (id_transaccion, id_producto, id_alias, nombre_original_ticket, cantidad,
            unidad_medida, precio_unitario_medida, importe_linea, cantidad_medida,
            unidad_base, precio_por_base)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id_linea;
    """
    try:
        formato = (
            obtener_formato_alias(id_alias)
            if id_alias is not None else None)
        cantidad_medida: Optional[float] = None
        unidad_base: Optional[str] = None
        precio_por_base: Optional[float] = None
        with _obtener_cursor(cursor) as cur:
            unidad_producto: Optional[str] = None
            if id_producto is not None:
                cur.execute(
                    'SELECT unidad_base FROM kina.productos '
                    'WHERE id_producto = %s;',
                    (id_producto,),)
                producto = cur.fetchone()
                if producto is not None:
                    unidad_producto = producto[0]
            medida = calcular_medida(
                cantidad,
                unidad_medida,
                formato.get('formato_modo') if formato else None,
                formato.get('formato_cantidad') if formato else None,
                formato.get('formato_unidad') if formato else None,)
            if medida is not None and medida[1] == unidad_producto:
                cantidad_medida, unidad_base = medida
                precio_por_base = importe_linea / cantidad_medida
            cur.execute(
                sql,
                (id_transaccion, id_producto, id_alias, nombre_original_ticket,
                    cantidad, unidad_medida, precio_unitario_medida,
                    importe_linea, cantidad_medida, unidad_base,
                    precio_por_base))
            fila = cur.fetchone()
            if fila is None:
                raise RuntimeError('Fallo al obtener id linea')
            id_linea = fila[0]
            return id_linea
    except Exception as e:
        logger.error('[INSERTAR_LINEA] --> error: %s', e)
        raise


#----| Aplicar medida manual a línea
def aplicar_medida_linea(id_linea: int, cantidad: float, unidad: str) -> bool:
    """Guarda la medida indicada si coincide con la unidad base del producto."""
    sql_linea = """
        SELECT lt.importe_linea, p.unidad_base
        FROM kina.lineas_ticket lt
        JOIN kina.productos p ON p.id_producto = lt.id_producto
        WHERE lt.id_linea = %s;
    """
    sql_actualizar = """
        UPDATE kina.lineas_ticket
        SET cantidad_medida = %s, unidad_base = %s, precio_por_base = %s,
            medida_descartada = FALSE
        WHERE id_linea = %s;
    """
    try:
        cantidad_medida, unidad_base = convertir_a_base(cantidad, unidad)
        if cantidad_medida <= 0:
            raise ValueError('La cantidad debe ser positiva')
        with _obtener_cursor() as cur:
            cur.execute(sql_linea, (id_linea,))
            fila = cur.fetchone()
            if fila is None or fila[1] != unidad_base:
                return False
            precio_por_base = float(fila[0]) / cantidad_medida
            cur.execute(
                sql_actualizar,
                (cantidad_medida, unidad_base, precio_por_base, id_linea))
            return cur.rowcount > 0
    except Exception as e:
        logger.error('[APLICAR_MEDIDA_LINEA] --> error: %s', e)
        raise


#----| Listar líneas sin precio por unidad base
def listar_lineas_sin_medida(id_transaccion: int) -> List[Dict[str, Any]]:
    """Lista las líneas de una transacción que aún no tienen medida calculada."""
    sql = """
        SELECT id_linea, id_producto, id_alias, nombre_original_ticket,
                cantidad, unidad_medida, precio_unitario_medida, importe_linea,
                cantidad_medida, unidad_base, precio_por_base,
                p.unidad_base AS unidad_base_producto
        FROM kina.lineas_ticket l
        LEFT JOIN kina.productos p ON p.id_producto = l.id_producto
        WHERE id_transaccion = %s AND precio_por_base IS NULL
            AND medida_descartada = FALSE
        ORDER BY l.id_linea;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (id_transaccion,))
            if cur.description is None:
                return []
            columnas = [descripcion[0] for descripcion in cur.description]
            return [dict(zip(columnas, fila)) for fila in cur.fetchall()]
    except Exception as e:
        logger.error('[LISTAR_LINEAS_SIN_MEDIDA] --> error: %s', e)
        raise

#----| Listar sin medida
def listar_lineas_sin_medida_todas(
        offset: int = 0, limite: int = 5) -> List[Dict[str, Any]]:
    """Lista medidas pendientes de cualquier ticket, más recientes primero."""
    sql = """
        SELECT lt.id_linea, lt.nombre_original_ticket, lt.importe_linea,
                lt.cantidad, lt.unidad_medida, lt.id_alias, lt.id_producto,
                p.nombre_estandar AS nombre_producto,
                p.unidad_base AS unidad_base_producto,
                e.nombre AS establecimiento,
                t.fecha_hora AS fecha_ticket
        FROM kina.lineas_ticket AS lt
        JOIN kina.transacciones AS t ON t.id_transaccion = lt.id_transaccion
        LEFT JOIN kina.productos AS p ON p.id_producto = lt.id_producto
        LEFT JOIN kina.establecimientos AS e
            ON e.id_establecimiento = t.id_establecimiento
        WHERE lt.precio_por_base IS NULL
            AND lt.medida_descartada = FALSE
        ORDER BY t.fecha_hora DESC, lt.id_linea DESC
        OFFSET %s LIMIT %s;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (max(0, offset), max(0, limite)))
            if cur.description is None:
                return []
            columnas = [descripcion[0] for descripcion in cur.description]
            return [dict(zip(columnas, fila)) for fila in cur.fetchall()]
    except Exception as e:
        logger.error('[LISTAR_LINEAS_SIN_MEDIDA_TODAS] --> error: %s', e)
        raise

#----| Obtener linea sin medida
def obtener_linea_sin_medida(id_linea: int) -> Optional[Dict[str, Any]]:
    """Obtiene una línea todavía pendiente de medida con datos de su ticket."""
    sql = """
        SELECT lt.id_linea, lt.nombre_original_ticket, lt.importe_linea,
                lt.cantidad, lt.unidad_medida, lt.id_alias, lt.id_producto,
                p.nombre_estandar AS nombre_producto,
                p.unidad_base AS unidad_base_producto,
                e.nombre AS establecimiento,
                t.fecha_hora AS fecha_ticket
        FROM kina.lineas_ticket AS lt
        JOIN kina.transacciones AS t ON t.id_transaccion = lt.id_transaccion
        LEFT JOIN kina.productos AS p ON p.id_producto = lt.id_producto
        LEFT JOIN kina.establecimientos AS e
            ON e.id_establecimiento = t.id_establecimiento
        WHERE lt.id_linea = %s AND lt.precio_por_base IS NULL
            AND lt.medida_descartada = FALSE;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (id_linea,))
            fila = cur.fetchone()
            if fila is None or cur.description is None:
                return None
            columnas = [descripcion[0] for descripcion in cur.description]
            return dict(zip(columnas, fila))
    except Exception as e:
        logger.error('[OBTENER_LINEA_SIN_MEDIDA] --> error: %s', e)
        raise

#----| Descartar medida linea
def descartar_medida_linea(id_linea: int) -> bool:
    """Marca como descartada una línea que no recibirá medida."""
    sql = """
        UPDATE kina.lineas_ticket
        SET medida_descartada = TRUE
        WHERE id_linea = %s AND precio_por_base IS NULL;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (id_linea,))
            return cur.rowcount > 0
    except Exception as e:
        logger.error('[DESCARTAR_MEDIDA_LINEA] --> error: %s', e)
        raise


#----| Recalcular líneas de un alias
def recalcular_lineas_alias(id_alias: int) -> int:
    """Recalcula las medidas de todas las líneas asociadas al alias."""
    sql_listar = """
        SELECT lt.id_linea, lt.cantidad, lt.unidad_medida, lt.importe_linea,
                COALESCE(p.unidad_base, pa.unidad_base) AS unidad_producto
        FROM kina.lineas_ticket lt
        LEFT JOIN kina.productos p ON p.id_producto = lt.id_producto
        LEFT JOIN kina.alias_productos a ON a.id_alias = lt.id_alias
        LEFT JOIN kina.productos pa ON pa.id_producto = a.id_producto
        WHERE lt.id_alias = %s
            AND lt.medida_descartada = FALSE
        ORDER BY lt.id_linea;
    """
    sql_actualizar = """
        UPDATE kina.lineas_ticket
        SET cantidad_medida = %s, unidad_base = %s, precio_por_base = %s
        WHERE id_linea = %s;
    """
    try:
        formato = obtener_formato_alias(id_alias)
        with _obtener_cursor() as cur:
            cur.execute(sql_listar, (id_alias,))
            if cur.description is None:
                return 0
            columnas = [descripcion[0] for descripcion in cur.description]
            lineas = [
                dict(zip(columnas, fila)) for fila in cur.fetchall()
            ]
            actualizadas = 0
            for linea in lineas:
                medida = calcular_medida(
                    linea['cantidad'],
                    linea['unidad_medida'],
                    formato.get('formato_modo') if formato else None,
                    formato.get('formato_cantidad') if formato else None,
                    formato.get('formato_unidad') if formato else None,)
                cantidad_medida: Optional[float] = None
                unidad_base: Optional[str] = None
                precio_por_base: Optional[float] = None
                if (
                    medida is not None
                    and medida[1] == linea['unidad_producto']):
                    cantidad_medida, unidad_base = medida
                    precio_por_base = (
                        float(linea['importe_linea']) / cantidad_medida)
                cur.execute(
                    sql_actualizar,
                    (cantidad_medida, unidad_base, precio_por_base, linea['id_linea'],),)
                actualizadas += cur.rowcount
            return actualizadas
    except Exception as e:
        logger.error('[RECALCULAR_LINEAS_ALIAS] --> error: %s', e)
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


#----| Listar tickets subidos
def listar_tickets_subidos(
        limite: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
    """Devuelve tickets subidos, más recientes primero."""
    sql = """
        SELECT t.id_transaccion, t.fecha_hora, t.importe_total, t.estado,
                t.origen, e.nombre AS nombre_establecimiento,
                COALESCE((
                    SELECT COUNT(*)
                    FROM kina.lineas_ticket l
                    WHERE l.id_transaccion = t.id_transaccion
                ), 0) AS numero_lineas
        FROM kina.transacciones t
        LEFT JOIN kina.establecimientos e
            ON t.id_establecimiento = e.id_establecimiento
        WHERE t.tiene_ticket = TRUE
            AND t.origen = 'ticket'
        ORDER BY t.fecha_hora DESC
        LIMIT %s OFFSET %s;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (limite, max(0, offset)))
            if cur.description is None:
                return []
            cols = [desc[0] for desc in cur.description]
            return [dict(zip(cols, fila)) for fila in cur.fetchall()]
    except Exception as e:
        logger.error('[LISTAR_TICKETS_SUBIDOS] --> error: %s', e)
        raise


#----| Obtener detalle de ticket subido
def obtener_detalle_ticket_subido(
        id_transaccion: int) -> Optional[Dict[str, Any]]:
    """Obtiene una transacción de ticket y sus líneas."""
    sql_ticket = """
        SELECT t.id_transaccion, t.fecha_hora, t.importe_total, t.estado,
                t.tiene_ticket, t.origen,
                e.nombre AS nombre_establecimiento
        FROM kina.transacciones t
        LEFT JOIN kina.establecimientos e
            ON t.id_establecimiento = e.id_establecimiento
        WHERE t.id_transaccion = %s
            AND t.tiene_ticket = TRUE
            AND t.origen = 'ticket';
    """
    sql_lineas = """
        SELECT l.id_linea, l.nombre_original_ticket, l.cantidad,
                l.unidad_medida, l.importe_linea, l.cantidad_medida,
                l.unidad_base, l.precio_por_base,
                p.nombre_estandar AS nombre_producto
        FROM kina.lineas_ticket l
        LEFT JOIN kina.productos p ON p.id_producto = l.id_producto
        WHERE l.id_transaccion = %s
        ORDER BY l.id_linea;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql_ticket, (id_transaccion,))
                fila = cursor.fetchone()
                if fila is None or cursor.description is None:
                    return None
                columnas = [desc[0] for desc in cursor.description]
                ticket = dict(zip(columnas, fila))
                cursor.execute(sql_lineas, (id_transaccion,))
                if cursor.description is None:
                    raise RuntimeError(
                        'No se pudieron leer las líneas del ticket',
                    )
                columnas_linea = [
                    desc[0] for desc in cursor.description
                ]
                ticket['lineas'] = [
                    dict(zip(columnas_linea, linea))
                    for linea in cursor.fetchall()
                ]
                return ticket
    except Exception as e:
        logger.error('[OBTENER_DETALLE_TICKET_SUBIDO] --> error: %s', e)
        raise


#----| Listar transacciones para revisar
def listar_transacciones_revisar(
        limite: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
    """Devuelve transacciones marcadas para revisión manual."""
    sql = """
        SELECT t.id_transaccion, t.fecha_hora, t.importe_total,
                e.nombre AS nombre_establecimiento,
                COALESCE((
                    SELECT SUM(l.importe_linea)
                    FROM kina.lineas_ticket l
                    WHERE l.id_transaccion = t.id_transaccion
                ), 0) AS suma_lineas
        FROM kina.transacciones t
        LEFT JOIN kina.establecimientos e
            ON t.id_establecimiento = e.id_establecimiento
        WHERE t.estado = 'revisar'
        ORDER BY t.fecha_hora DESC
        LIMIT %s OFFSET %s;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (limite, max(0, offset)))
            if cur.description is None:
                return []
            cols = [desc[0] for desc in cur.description]
            resultados = [dict(zip(cols, fila)) for fila in cur.fetchall()]
            return resultados
    except Exception as e:
        logger.error('[LISTAR_TRANSACCIONES_REVISAR] --> error: %s', e)
        raise


#----| Obtener detalle de un ticket por revisar
def obtener_detalle_ticket_revision(
        id_transaccion: int) -> Optional[Dict[str, Any]]:
    """Obtiene el ticket y sus líneas mientras siga en revisión."""
    sql_ticket = """
        SELECT t.id_transaccion, t.fecha_hora, t.importe_total,
                t.hash_ticket, e.nombre AS nombre_establecimiento
        FROM kina.transacciones t
        LEFT JOIN kina.establecimientos e
            ON e.id_establecimiento = t.id_establecimiento
        WHERE t.id_transaccion = %s AND t.estado = 'revisar';
    """
    sql_lineas = """
        SELECT l.id_linea, l.nombre_original_ticket, l.cantidad,
                l.unidad_medida, l.importe_linea, l.cantidad_medida,
                l.unidad_base, l.precio_por_base
        FROM kina.lineas_ticket l
        WHERE l.id_transaccion = %s
        ORDER BY l.id_linea;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql_ticket, (id_transaccion,))
                fila = cursor.fetchone()
                if fila is None or cursor.description is None:
                    return None
                columnas = [desc[0] for desc in cursor.description]
                ticket = dict(zip(columnas, fila))
                cursor.execute(sql_lineas, (id_transaccion,))
                if cursor.description is None:
                    raise RuntimeError(
                        'No se pudieron leer las líneas del ticket',
                    )
                columnas_linea = [
                    desc[0] for desc in cursor.description
                ]
                ticket['lineas'] = [
                    dict(zip(columnas_linea, linea))
                    for linea in cursor.fetchall()
                ]
                return ticket
    except Exception as e:
        logger.error('[OBTENER_DETALLE_TICKET_REVISION] --> error: %s', e)
        raise


#----| Guardar correcciones de un ticket por revisar
def guardar_revision_ticket(
        id_transaccion: int,
        importe_total: Decimal,
        cambios_lineas: List[Dict[str, Any]],
        tolerancia: Decimal) -> Optional[Dict[str, Any]]:
    """Guarda el total y los cambios de líneas en una única transacción."""
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id_transaccion
                    FROM kina.transacciones
                    WHERE id_transaccion = %s AND estado = 'revisar'
                    FOR UPDATE;
                    """,
                    (id_transaccion,),
                )
                if cursor.fetchone() is None:
                    return None
                cursor.execute(
                    """
                    SELECT id_linea, id_producto, id_alias,
                            medida_descartada, cantidad, unidad_medida,
                            cantidad_medida, unidad_base
                    FROM kina.lineas_ticket
                    WHERE id_transaccion = %s
                    FOR UPDATE;
                    """,
                    (id_transaccion,),
                )
                lineas_actuales = {
                    int(fila[0]): {
                        'id_producto': fila[1],
                        'id_alias': fila[2],
                        'medida_descartada': fila[3],
                        'cantidad': fila[4],
                        'unidad_medida': fila[5],
                        'cantidad_medida': fila[6],
                        'unidad_base': fila[7],
                    }
                    for fila in cursor.fetchall()
                }
                ids_lineas = set(lineas_actuales)
                ids_cambiados = [
                    int(linea['id_linea']) for linea in cambios_lineas
                ]
                if (
                    len(ids_cambiados) != len(set(ids_cambiados))
                    or not set(ids_cambiados).issubset(ids_lineas)
                ):
                    raise ValueError(
                        'Las correcciones incluyen líneas de otro ticket',
                    )
                for linea in cambios_lineas:
                    importe = Decimal(str(linea['importe_linea']))
                    cantidad = Decimal(str(linea['cantidad']))
                    unidad_medida = linea['unidad_medida']
                    linea_actual = lineas_actuales[int(linea['id_linea'])]
                    cursor.execute(
                        """
                        SELECT p.unidad_base, a.formato_modo,
                                a.formato_cantidad, a.formato_unidad
                        FROM (SELECT %s::INT AS id_producto,
                                    %s::INT AS id_alias) ids
                        LEFT JOIN kina.productos p
                            ON p.id_producto = ids.id_producto
                        LEFT JOIN kina.alias_productos a
                            ON a.id_alias = ids.id_alias;
                        """,
                        (
                            linea_actual['id_producto'],
                            linea_actual['id_alias'],
                        ),
                    )
                    formato = cursor.fetchone()
                    if formato is None:
                        raise RuntimeError(
                            'No se pudieron leer las unidades de la línea',
                        )
                    cantidad_medida = None
                    unidad_base = None
                    precio_por_base = None
                    cantidad_cambiada = (
                        cantidad
                        != Decimal(str(linea_actual['cantidad']))
                    )
                    unidad_cambiada = (
                        unidad_medida != linea_actual['unidad_medida']
                    )
                    medida_manual_vigente = (
                        not linea_actual['medida_descartada']
                        and not cantidad_cambiada
                        and not unidad_cambiada
                        and linea_actual['cantidad_medida'] is not None
                        and Decimal(str(
                            linea_actual['cantidad_medida'],
                        )) > 0
                        and linea_actual['unidad_base'] == formato[0]
                    )
                    if medida_manual_vigente:
                        cantidad_medida = linea_actual['cantidad_medida']
                        unidad_base = linea_actual['unidad_base']
                        precio_por_base = (
                            float(importe) / float(cantidad_medida)
                        )
                    elif not linea_actual['medida_descartada']:
                        medida = calcular_medida(
                            float(cantidad),
                            unidad_medida,
                            formato[1],
                            formato[2],
                            formato[3],
                        )
                        if medida is not None and medida[1] == formato[0]:
                            cantidad_medida, unidad_base = medida
                            precio_por_base = (
                                float(importe) / cantidad_medida
                            )
                    precio_unitario = (
                        float(importe / cantidad)
                        if unidad_medida is not None else None
                    )
                    cursor.execute(
                        """
                        UPDATE kina.lineas_ticket
                        SET nombre_original_ticket = %s,
                            cantidad = %s,
                            unidad_medida = %s,
                            importe_linea = %s,
                            precio_unitario_medida = %s,
                            cantidad_medida = %s,
                            unidad_base = %s,
                            precio_por_base = %s
                        WHERE id_linea = %s AND id_transaccion = %s;
                        """,
                        (
                            linea['nombre_original_ticket'],
                            cantidad,
                            unidad_medida,
                            importe,
                            precio_unitario,
                            cantidad_medida,
                            unidad_base,
                            precio_por_base,
                            int(linea['id_linea']),
                            id_transaccion,
                        ),
                    )
                    if cursor.rowcount != 1:
                        raise LookupError(
                            'No se pudo actualizar una línea del ticket',
                        )
                cursor.execute(
                    """
                    SELECT COALESCE(SUM(importe_linea), 0)
                    FROM kina.lineas_ticket
                    WHERE id_transaccion = %s;
                    """,
                    (id_transaccion,),
                )
                fila_suma = cursor.fetchone()
                if fila_suma is None:
                    raise RuntimeError(
                        'No se pudo calcular la suma de las líneas',
                    )
                suma_lineas = Decimal(str(fila_suma[0]))
                diferencia = abs(importe_total - suma_lineas)
                estado = (
                    'revisar' if diferencia > tolerancia else 'ok'
                )
                cursor.execute(
                    """
                    UPDATE kina.transacciones
                    SET importe_total = %s, estado = %s
                    WHERE id_transaccion = %s AND estado = 'revisar';
                    """,
                    (importe_total, estado, id_transaccion),
                )
                if cursor.rowcount != 1:
                    raise LookupError(
                        'El ticket ya no está pendiente de revisión',
                    )
                return {
                    'importe_total': importe_total,
                    'suma_lineas': suma_lineas,
                    'diferencia': diferencia,
                    'estado': estado,
                }
    except Exception as e:
        logger.error('[GUARDAR_REVISION_TICKET] --> error: %s', e)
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
