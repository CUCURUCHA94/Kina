"""Módulo de acceso a datos del catálogo bajo el esquema `kina`."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Optional, Tuple
import logging
#--| Mis imports
from src.database.conexdb import gestionar_conexion
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('sv-catalogo', 'catalogo.log')


## -- ## -- ## -- ## --| FUNCIONES|-- ## -- ## -- ## -- ##
#----| Insertar categoría
def insertar_categoria(nombre_categoria: str) -> Optional[int]:
    """Inserta o actualiza una categoría y devuelve su id.

    Args:
        nombre_categoria: Nombre descriptivo de la categoría.
    Returns:
        int|None: Id de la categoría o None si falla.
    """
    if not nombre_categoria:
        logger.warning('[CATALOGO] --> Categoría nula o vacía')
        return None
    sql = """
        INSERT INTO kina.Categorias (nombre)
        VALUES (%s)
        ON CONFLICT (nombre) DO UPDATE SET nombre = EXCLUDED.nombre
        RETURNING id_categoria;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql, (nombre_categoria, ))
                fila = cursor.fetchone()
                if fila is None:
                    logger.error('[CATALOGO] --> ID de categoría no devuelto')
                    raise RuntimeError('Fallo al obtener id categoría')
                return fila[0]
    except Exception as e:
        logger.error('[CATALOGO] --> Error al insertar categoría: %s', e)
        raise


#----| Insertar producto
def insertar_producto(nombre_estandar: str, unidad_base: str,
                        id_categoria: Optional[int]) -> Optional[int]:
    """Inserta un producto; si ya existe, devuelve su id.

    Args:
        nombre_estandar: Nombre limpio del producto.
        unidad_base: Unidad base del producto.
        id_categoria: Id de categoría (puede ser None).
    Returns:
        int|None: Id del producto o None si falla.
    """
    if not nombre_estandar:
        logger.warning('[CATALOGO] --> Producto sin nombre')
        return None
    sql_insert = """
        INSERT INTO kina.Productos (nombre_estandar, unidad_base, id_categoria)
        VALUES (%s, %s, %s)
        ON CONFLICT (nombre_estandar) DO NOTHING
        RETURNING id_producto;
    """
    sql_select = """
        SELECT id_producto FROM kina.Productos WHERE nombre_estandar = %s;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql_insert,
                                (nombre_estandar, unidad_base, id_categoria))
                fila = cursor.fetchone()
                if fila is None:
                    cursor.execute(sql_select, (nombre_estandar, ))
                    fila = cursor.fetchone()
                if fila is None:
                    logger.error('[CATALOGO] --> ID de producto no devuelto')
                    raise RuntimeError('Fallo al obtener id producto')
                return fila[0]
    except Exception as e:
        logger.error('[CATALOGO] --> Error al insertar producto: %s', e)
        raise


#----| Insertar alias de producto
def insertar_alias(id_producto: int, alias: str,
                    id_establecimiento: Optional[int], confianza: float,
                    verificado: bool) -> None:
    """Asocia un alias a un producto; si ya existe, no hace nada.

    Args:
        id_producto: Id del producto.
        alias: Texto del alias.
        id_establecimiento: Id del establecimiento (puede ser None).
        confianza: Nivel de confianza (0‑1).
        verificado: Marca si el alias está verificado.
    """
    sql = """
        INSERT INTO kina.Alias_Productos (id_producto, alias, id_establecimiento, confianza, verificado)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT DO NOTHING;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql, (id_producto, alias, id_establecimiento,
                                    confianza, verificado))
    except Exception as e:
        logger.error('[CATALOGO] --> Error al insertar alias: %s', e)
        raise


#----| Buscar producto por alias
def buscar_producto_por_alias(
        alias: str,
        id_establecimiento: Optional[int]) -> Optional[Tuple[int, int]]:
    """Busca el id de producto y el id de alias asociados a un alias.

    Primero intenta un alias específico del establecimiento y, si no
    encuentra nada, busca un alias genérico (id_establecimiento IS NULL).

    Args:
        alias: Texto del alias a buscar.
        id_establecimiento: Id del establecimiento (puede ser None).
    Returns:
        tuple[int, int]|None: Tupla `(id_producto, id_alias)` o None si no
        existe.
    """
    sql_specific = """
        SELECT id_producto, id_alias FROM kina.Alias_Productos
        WHERE alias = %s AND id_establecimiento = %s;
    """
    sql_generic = """
        SELECT id_producto, id_alias FROM kina.Alias_Productos
        WHERE alias = %s AND id_establecimiento IS NULL;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql_specific, (alias, id_establecimiento))
                fila = cursor.fetchone()
                if fila:
                    return (fila[0], fila[1])
                cursor.execute(sql_generic, (alias, ))
                fila = cursor.fetchone()
                return (fila[0], fila[1]) if fila else None
    except Exception as e:
        logger.error('[CATALOGO] --> Error al buscar alias: %s', e)
        raise
