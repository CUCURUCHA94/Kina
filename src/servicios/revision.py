"""Servicio para revisar elementos pendientes de verificación."""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import logging
from typing import Dict, List, Any
#--| Mis imports
from src.database.catalogo import (
    actualizar_categoria_producto as _actualizar_categoria_producto,
    actualizar_unidad_producto as _actualizar_unidad_producto,
    listar_alias_pendientes,
    listar_productos_similares as _listar_productos_similares,
    listar_productos_pendientes,
    marcar_alias_verificado,
    marcar_producto_verificado,
)
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('sv-revision', 'revision.log')

## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Actualizar categoría de producto
def actualizar_categoria_producto(id_producto: int, id_categoria: int) -> bool:
    """Actualiza la categoría de un producto."""
    return _actualizar_categoria_producto(id_producto, id_categoria)


#----| Actualizar unidad de producto
def actualizar_unidad_producto(id_producto: int, unidad_base: str) -> bool:
    """Actualiza la unidad base de un producto."""
    return _actualizar_unidad_producto(id_producto, unidad_base)


#----| Listar productos similares
def listar_productos_similares(
        texto: str, limite: int = 5) -> List[Dict[str, Any]]:
    """Busca productos similares por nombre."""
    return _listar_productos_similares(texto, limite)


#----| Listar pendientes de verificación
def listar_pendientes_verificacion(
        offset: int = 0, limite: int = 10) -> List[Dict[str, Any]]:
    """Devuelve alias y productos pendientes, colocando primero los alias.

    Args:
        offset: Número de filas que se omiten en la lista combinada.
        limite: Número máximo de filas que se devuelven.
    Returns:
        Lista de elementos pendientes con su tipo ('alias' o 'producto').
    """
    offset = max(0, offset)
    if limite <= 0:
        return []
    limite_consulta = offset + limite
    alias_pendientes: List[Dict[str, Any]] = listar_alias_pendientes(
        limite_consulta,
    )
    productos_pendientes: List[Dict[str, Any]] = listar_productos_pendientes(
        limite_consulta,
    )
    pendientes = (
        [dict(fila, tipo='alias') for fila in alias_pendientes]
        + [dict(fila, tipo='producto') for fila in productos_pendientes]
    )
    return pendientes[offset:offset + limite]


#----| Marcar elemento como verificado
def marcar_verificado(tipo: str, id_item: int) -> bool:
    """Marca un alias o producto como verificado.

    Args:
        tipo: Tipo de elemento ('alias' o 'producto').
        id_item: Identificador del alias o producto.
    Returns:
        True si se modificó una fila; False en caso contrario.
    Raises:
        ValueError: Si el tipo no es 'alias' ni 'producto'.
    """
    if tipo == 'alias':
        return marcar_alias_verificado(id_item)
    if tipo == 'producto':
        return marcar_producto_verificado(id_item)
    raise ValueError(f'Tipo de elemento no válido: {tipo}')
