"""Servicio para resolver líneas pendientes asignando producto y alias"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import logging
from typing import Dict, List, Optional, Any
#--| Mis imports
from src.database.conexdb import gestionar_conexion
from src.database.catalogo import (
    crear_categoria,
    insertar_producto,
    insertar_alias,
    listar_categorias,
    listar_productos,
    buscar_producto_por_nombre,
)
from src.database.transacciones import (
    listar_lineas_pendientes,
    asignar_producto_a_lineas,
)
from src.servicios.normalizacion import normalizar_texto
from src.ia.clasificacion import clasificar_lineas
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('sv-pendientes', 'pendientes.log')

## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Resolver línea pendiente
def resolver_linea(
        id_linea: int,
        id_establecimiento: Optional[int],
        nombre_original: str,
        nombre_producto: str,
        unidad_base: str,
        nombre_categoria: str,
        verificado: bool = False,
        origen: str = 'ia') -> Dict[str, Any]:
    """Resuelve una línea pendiente creando producto, alias y asignando a líneas coincidentes.

    Args:
        id_linea: Identificador de la línea que inicia la resolución.
        id_establecimiento: Id del establecimiento del ticket (puede ser None).
        nombre_original: Texto original de la línea en el ticket.
        nombre_producto: Nombre estandarizado del producto.
        unidad_base: Unidad base del producto (kg, l, ud).
        nombre_categoria: Nombre de la categoría del producto.
        verificado: Si el alias queda verificado (default False).
        origen: Origen del alias 'ia' o 'manual' (default 'ia').
    Returns:
        Dict con id_producto, id_alias y lineas_asignadas.
    Raises:
        ValueError: Si unidad_base no es válida tras conversión.
    """
    #Paso 1: validar y convertir unidad_base
    unidad_limpia: str = unidad_base.strip().lower()
    if unidad_limpia in ('g', 'gr', 'gramo', 'gramos'):
        unidad_limpia = 'kg'
    elif unidad_limpia in ('ml', 'mililitro', 'mililitros'):
        unidad_limpia = 'l'
    elif unidad_limpia not in ('kg', 'l', 'ud'):
        logger.error('[PENDIENTES] --> unidad_base inválida: %s', unidad_base)
        raise ValueError(f'Unidad base no válida: {unidad_base}')

    #Paso 2: crear o recuperar categoría y producto
    id_categoria: Optional[int] = (
        crear_categoria(nombre_categoria)[0]
        if nombre_categoria and nombre_categoria.strip()
        else None
    )
    #Reutilizar producto existente si el nombre ya existe
    nombre_limpio: str = nombre_producto.strip().lower()
    id_producto: Optional[int] = buscar_producto_por_nombre(nombre_limpio)
    if id_producto is None:
        id_producto = insertar_producto(
            nombre_estandar=nombre_limpio,
            unidad_base=unidad_limpia,
            id_categoria=id_categoria,
        )
    if id_producto is None:
        logger.error('[PENDIENTES] --> no se pudo crear/recuperar producto')
        raise RuntimeError('Fallo al obtener id_producto')

    #Paso 3: normalizar nombre_original y crear alias
    alias_normalizado: str = normalizar_texto(nombre_original)
    confianza: float = 0.8 if origen == 'ia' else 1.0
    id_alias: Optional[int] = insertar_alias(
        id_producto=id_producto,
        alias=alias_normalizado,
        id_establecimiento=id_establecimiento,
        confianza=confianza,
        verificado=verificado,
        origen=origen,
    )
    if id_alias is None:
        logger.error('[PENDIENTES] --> no se pudo crear/recuperar alias')
        raise RuntimeError('Fallo al obtener id_alias')

    #Paso 4: buscar líneas pendientes del mismo establecimiento con alias coincidente
    logger.info('[PENDIENTES] --> resolviendo a partir de id_linea=%s', id_linea)
    lineas_pendientes: List[Dict[str, Any]] = listar_lineas_pendientes()
    ids_coincidentes: List[int] = []
    for linea in lineas_pendientes:
        if linea.get('id_establecimiento') == id_establecimiento:
            nombre_ticket: str = str(linea.get('nombre_original_ticket') or '')
            if normalizar_texto(nombre_ticket) == alias_normalizado:
                ids_coincidentes.append(linea['id_linea'])

    #Paso 5: asignar producto y alias a líneas coincidentes
    lineas_asignadas: int = 0
    if ids_coincidentes:
        lineas_asignadas = asignar_producto_a_lineas(
            ids_lineas=ids_coincidentes,
            id_producto=id_producto,
            id_alias=id_alias,
        )
        logger.info(
            '[PENDIENTES] --> %s líneas asignadas a producto %s',
            lineas_asignadas, id_producto,
        )

    return {
        'id_producto': id_producto,
        'id_alias': id_alias,
        'lineas_asignadas': lineas_asignadas,
    }


#----| Clasificar y resolver líneas pendientes en lote
def clasificar_pendientes(limite: int = 100) -> Dict[str, int]:
    """Clasifica y resuelve líneas pendientes agrupando por establecimiento y nombre normalizado.

    Args:
        limite: Número máximo de líneas pendientes a procesar.
    Returns:
        Dict con grupos_procesados, lineas_asignadas, grupos_fallidos.
    """
    #Paso 1: listar líneas pendientes
    lineas: List[Dict[str, Any]] = listar_lineas_pendientes(limite)
    if not lineas:
        logger.info('[PENDIENTES] --> no hay líneas pendientes para clasificar')
        return {'grupos_procesados': 0, 'lineas_asignadas': 0, 'grupos_fallidos': 0}

    #Paso 2: agrupar por (id_establecimiento, normalizar_texto(nombre_original_ticket))
    grupos: Dict[tuple, List[Dict[str, Any]]] = {}
    for linea in lineas:
        id_est = linea.get('id_establecimiento')
        nombre_orig = str(linea.get('nombre_original_ticket') or '')
        clave_norm = normalizar_texto(nombre_orig)
        clave_grupo = (id_est, clave_norm)
        if clave_grupo not in grupos:
            grupos[clave_grupo] = []
        grupos[clave_grupo].append(linea)

    #Paso 3: preparar líneas representativas para la IA (una por grupo)
    lineas_ia: List[Dict[str, Any]] = []
    for idx, (clave_grupo, lineas_grupo) in enumerate(grupos.items()):
        primera = lineas_grupo[0]
        lineas_ia.append({
            'indice': idx,
            'nombre_original_ticket': primera.get('nombre_original_ticket', ''),
            'unidad_medida': primera.get('unidad_medida'),
        })

    #Paso 4: obtener categorías y productos existentes; clasificar
    categorias_db: List[Dict[str, Any]] = listar_categorias()
    nombres_categorias: List[str] = [cat['nombre'] for cat in categorias_db]
    productos_db: List[Dict[str, Any]] = listar_productos()

    try:
        propuestas: List[Dict[str, Any]] = clasificar_lineas(
            lineas_ia, nombres_categorias, productos_db,
        )
    except Exception as e:
        logger.error('[PENDIENTES] --> error en clasificar_lineas: %s', e)
        return {'grupos_procesados': 0, 'lineas_asignadas': 0, 'grupos_fallidos': len(grupos)}

    #Paso 5: resolver cada propuesta para su grupo
    grupos_procesados = 0
    lineas_asignadas_total = 0
    grupos_fallidos = 0

    for propuesta in propuestas:
        idx = propuesta.get('indice')
        if idx is None or idx >= len(list(grupos.keys())):
            logger.warning('[PENDIENTES] --> índice de propuesta inválido: %s', idx)
            continue
        clave_grupo = list(grupos.keys())[idx]
        lineas_grupo = grupos[clave_grupo]
        id_est = clave_grupo[0]

        try:
            resultado = resolver_linea(
                id_linea=lineas_grupo[0]['id_linea'],
                id_establecimiento=id_est,
                nombre_original=lineas_grupo[0]['nombre_original_ticket'],
                nombre_producto=propuesta['nombre_estandar'],
                unidad_base=propuesta['unidad_base'],
                nombre_categoria=propuesta['categoria'],
                verificado=False,
                origen='ia',
            )
            lineas_asignadas_total += resultado.get('lineas_asignadas', 0)
            grupos_procesados += 1
        except Exception as e:
            logger.error('[PENDIENTES] --> error resolviendo grupo %s: %s', clave_grupo, e)
            grupos_fallidos += 1

    logger.info(
        '[PENDIENTES] --> grupos_procesados=%s lineas_asignadas=%s grupos_fallidos=%s',
        grupos_procesados, lineas_asignadas_total, grupos_fallidos,
    )
    return {
        'grupos_procesados': grupos_procesados,
        'lineas_asignadas': lineas_asignadas_total,
        'grupos_fallidos': grupos_fallidos,
    }


#----| Reasignar alias a otro producto
def reasignar_alias(id_alias: int, id_producto_nuevo: int) -> Dict[str, Any]:
    """Cambia el producto de un alias y actualiza todas las líneas que lo usan.

    Args:
        id_alias: Id del alias a reasignar.
        id_producto_nuevo: Id del producto destino.
    Returns:
        Dict con lineas_reasignadas.
    """
    sql_update_alias = """
        UPDATE kina.Alias_Productos
        SET id_producto = %s
        WHERE id_alias = %s;
    """
    sql_lineas = """
        SELECT id_linea FROM kina.lineas_ticket
        WHERE id_alias = %s;
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(sql_update_alias, (id_producto_nuevo, id_alias))
                cursor.execute(sql_lineas, (id_alias,))
                filas = cursor.fetchall()
                ids_lineas: List[int] = [f[0] for f in filas]
                lineas_reasignadas: int = 0
                if ids_lineas:
                    lineas_reasignadas = asignar_producto_a_lineas(
                        ids_lineas=ids_lineas,
                        id_producto=id_producto_nuevo,
                        id_alias=id_alias,
                        cursor=cursor,
                    )
        logger.info(
            '[PENDIENTES] --> alias %s reasignado a producto %s, %s lineas afectadas',
            id_alias, id_producto_nuevo, lineas_reasignadas,
        )
        return {'lineas_reasignadas': lineas_reasignadas}
    except Exception as e:
        logger.error('[PENDIENTES] --> error en reasignar_alias: %s', e)
        raise


#----| Buscar producto para reasignar alias
def buscar_producto_revision(nombre_producto: str) -> Optional[int]:
    """Busca un producto por su nombre normalizado."""
    return buscar_producto_por_nombre(nombre_producto)


#----| Crear producto para reasignar alias
def crear_producto_revision(
        nombre_producto: str, id_categoria: int, unidad_base: str) -> int:
    """Crea un producto con categoría y unidad seleccionadas."""
    if unidad_base not in ('kg', 'l', 'ud'):
        raise ValueError(f'Unidad base no válida: {unidad_base}')
    id_producto = insertar_producto(
        nombre_producto, unidad_base, id_categoria,
    )
    if id_producto is None:
        raise RuntimeError('No se pudo crear el producto')
    return id_producto
