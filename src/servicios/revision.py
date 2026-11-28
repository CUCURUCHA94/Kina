"""Servicio para revisar elementos pendientes de verificación."""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import logging
from typing import Dict, List, Any
#--| Mis imports
from src.database.catalogo import (
    listar_alias_pendientes,
    listar_productos_pendientes,
    marcar_alias_verificado,
    marcar_producto_verificado,
)
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('sv-revision', 'revision.log')

## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Listar pendientes de verificación
def listar_pendientes_verificacion(
        limite: int = 50) -> List[Dict[str, Any]]:
    """Devuelve alias y productos pendientes, colocando primero los alias.

    Args:
        limite: Número máximo de filas de cada tipo.
    Returns:
        Lista de elementos pendientes con su tipo ('alias' o 'producto').
    """
    alias_pendientes: List[Dict[str, Any]] = listar_alias_pendientes(limite)
    productos_pendientes: List[Dict[str, Any]] = listar_productos_pendientes(
        limite,
    )
    return (
        [dict(fila, tipo='alias') for fila in alias_pendientes]
        + [dict(fila, tipo='producto') for fila in productos_pendientes]
    )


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
