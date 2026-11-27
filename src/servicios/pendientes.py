"""Servicio para resolver líneas pendientes asignando producto y alias"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import logging
from typing import Dict, List, Optional, Any
#--| Mis imports
from src.database.catalogo import (
    insertar_categoria,
    insertar_producto,
    insertar_alias,
)
from src.database.transacciones import (
    listar_lineas_pendientes,
    asignar_producto_a_lineas,
)
from src.servicios.normalizacion import normalizar_texto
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
    id_categoria: Optional[int] = insertar_categoria(nombre_categoria)
    id_producto: Optional[int] = insertar_producto(
        nombre_estandar=nombre_producto,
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
