"""Módulo de análisis de gastos bajo el esquema `kina`."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import logging
from typing import Any, Dict, List
#--| Mis imports
from src.database.conexdb import gestionar_conexion
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('sv-analisis', 'analisis.log')

## -- ## -- ## -- ## --| FUNCIONES|-- ## -- ## -- ## -- ##
#----| Gasto por mes
def gasto_por_mes(meses: int = 6) -> List[Dict[str, Any]]:
    """Obtiene el gasto total agrupado por mes para los últimos meses.

    Args:
        meses: Cantidad de meses hacia atrás desde la fecha actual.
    Returns:
        List[Dict]: Lista ordenada de diccionarios con mes y total.
    """
    sql = """
        SELECT TO_CHAR(DATE_TRUNC('month', fecha_hora), 'YYYY-MM') AS mes,
                SUM(importe_total) AS total
        FROM kina.Transacciones
        WHERE fecha_hora >= NOW() - (%s * INTERVAL '1 month')
            AND fecha_hora <= NOW()
        GROUP BY DATE_TRUNC('month', fecha_hora)
        ORDER BY DATE_TRUNC('month', fecha_hora);
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql, (meses,))
                filas = cursor.fetchall()
                return [
                    {'mes': fila[0], 'total': float(fila[1])}
                    for fila in filas
                ]
    except Exception as e:
        logger.error('[GASTO_POR_MES] --> error: %s', e)
        raise


#----| Gasto por categoría
def gasto_por_categoria(
        fecha_desde: str,
        fecha_hasta: str) -> List[Dict[str, Any]]:
    """Obtiene el gasto agrupado por categoría en un rango de fechas.

    Args:
        fecha_desde: Inicio del rango incluido, en formato YYYY-MM-DD.
        fecha_hasta: Fin del rango excluido, en formato YYYY-MM-DD.
    Returns:
        List[Dict]: Lista de diccionarios con categoría y total, descendente.
    """
    sql = """
        SELECT categoria, SUM(total) AS total
        FROM (
            SELECT COALESCE(c.nombre,
                CASE WHEN lt.id_producto IS NULL THEN 'sin clasificar'
                     ELSE 'sin categoría' END) AS categoria,
                   SUM(lt.importe_linea) AS total
            FROM kina.Lineas_Ticket lt
            JOIN kina.Transacciones t
                ON t.id_transaccion = lt.id_transaccion
            LEFT JOIN kina.Productos p ON p.id_producto = lt.id_producto
            LEFT JOIN kina.Categorias c ON c.id_categoria = p.id_categoria
            WHERE t.fecha_hora >= %s
                AND t.fecha_hora < %s
            GROUP BY COALESCE(c.nombre,
                CASE WHEN lt.id_producto IS NULL THEN 'sin clasificar'
                     ELSE 'sin categoría' END)

            UNION ALL

            SELECT COALESCE(c.nombre, 'sin categoría') AS categoria,
                   SUM(t.importe_total) AS total
            FROM kina.Transacciones t
            LEFT JOIN kina.Categorias c ON c.id_categoria = t.id_categoria
            WHERE NOT EXISTS (
                SELECT 1 FROM kina.Lineas_Ticket lt
                WHERE lt.id_transaccion = t.id_transaccion
            )
                AND t.fecha_hora >= %s
                AND t.fecha_hora < %s
            GROUP BY c.nombre
        ) AS gastos
        GROUP BY categoria
        ORDER BY total DESC;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(
                    sql,
                    (fecha_desde, fecha_hasta, fecha_desde, fecha_hasta),
                )
                filas = cursor.fetchall()
                return [
                    {'categoria': fila[0], 'total': float(fila[1])}
                    for fila in filas
                ]
    except Exception as e:
        logger.error('[GASTO_POR_CATEGORIA] --> error: %s', e)
        raise


#----| Gasto por establecimiento
def gasto_por_establecimiento(
        fecha_desde: str,
        fecha_hasta: str) -> List[Dict[str, Any]]:
    """Obtiene el gasto agrupado por establecimiento en un rango de fechas.

    Args:
        fecha_desde: Inicio del rango incluido, en formato YYYY-MM-DD.
        fecha_hasta: Fin del rango excluido, en formato YYYY-MM-DD.
    Returns:
        List[Dict]: Lista de diccionarios con establecimiento y total.
    """
    sql = """
        SELECT COALESCE(e.nombre, 'sin establecimiento') AS establecimiento,
               SUM(t.importe_total) AS total
        FROM kina.Transacciones t
        LEFT JOIN kina.Establecimientos e
            ON e.id_establecimiento = t.id_establecimiento
        WHERE t.fecha_hora >= %s
            AND t.fecha_hora < %s
        GROUP BY COALESCE(e.nombre, 'sin establecimiento')
        ORDER BY total DESC;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql, (fecha_desde, fecha_hasta))
                filas = cursor.fetchall()
                return [
                    {'establecimiento': fila[0], 'total': float(fila[1])}
                    for fila in filas
                ]
    except Exception as e:
        logger.error('[GASTO_POR_ESTABLECIMIENTO] --> error: %s', e)
        raise
