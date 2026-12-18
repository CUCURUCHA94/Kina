"""Conversión explícita de cantidades a las unidades base del catálogo."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Optional, Tuple


## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Convertir a base
def convertir_a_base(cantidad: float, unidad: str) -> Tuple[float, str]:
    """Convierte gramos a kilogramos y mililitros a litros."""
    unidad_normalizada = unidad.strip().lower()
    valor = float(cantidad)
    if unidad_normalizada == 'g':
        return valor / 1000, 'kg'
    if unidad_normalizada == 'ml':
        return valor / 1000, 'l'
    if unidad_normalizada in ('kg', 'l', 'ud'):
        return valor, unidad_normalizada
    raise ValueError(f'Unidad no válida para conversión: {unidad}')


#----| Calcular medida
def calcular_medida(
        cantidad: float,
        unidad_linea: Optional[str],
        formato_modo: Optional[str],
        formato_cantidad: Optional[float],
        formato_unidad: Optional[str]) -> Optional[Tuple[float, str]]:
    """Calcula una medida solo con unidades explícitas o un formato fijo."""
    if isinstance(unidad_linea, str):
        unidad_normalizada = unidad_linea.strip().lower()
        if unidad_normalizada in ('kg', 'g', 'l', 'ml'):
            return convertir_a_base(cantidad, unidad_normalizada)

    if (
        formato_modo != 'fijo'
        or formato_cantidad is None
        or formato_unidad is None
    ):
        return None

    unidad_base = formato_unidad.strip().lower()
    if unidad_base not in ('kg', 'l', 'ud'):
        return None
    return float(cantidad) * float(formato_cantidad), unidad_base
