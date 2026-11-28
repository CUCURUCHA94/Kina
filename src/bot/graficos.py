"""Funciones puras para generar gráficos de gastos en memoria."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from io import BytesIO
from typing import Any, Dict, List, Optional

import matplotlib
matplotlib.use('Agg')

import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
#--| Mis imports

## -- ## -- ## -- ## --| FUNCIONES|-- ## -- ## -- ## -- ##
#----| Formatear importe para los ejes
def _formatear_euros(importe: float, _posicion: Any = None) -> str:
    """Formatea un importe con separadores españoles y símbolo de euro.

    Args:
        importe: Valor numérico que se mostrará en el eje.
        _posicion: Posición del marcador, proporcionada por Matplotlib.
    Returns:
        Importe con dos decimales y símbolo de euro.
    """
    importe_formateado: str = f'{importe:,.2f}'
    return (
        importe_formateado
        .replace(',', 'X')
        .replace('.', ',')
        .replace('X', '.')
        + ' €'
    )


#----| Gráfico de gasto mensual
def grafico_gasto_mensual(
        filas: List[Dict[str, Any]]) -> Optional[BytesIO]:
    """Genera un gráfico de barras con el gasto agrupado por mes.

    Args:
        filas: Gastos con mes e importe total.
    Returns:
        Imagen PNG en memoria, o None si no hay filas.
    """
    if not filas:
        return None

    meses: List[str] = [str(fila.get('mes', '')) for fila in filas]
    totales: List[float] = [float(fila.get('total') or 0) for fila in filas]
    figura, eje = plt.subplots(figsize=(max(6, len(meses)), 4))
    eje.bar(meses, totales)
    eje.set_title('Gasto por mes')
    eje.set_xlabel('Mes')
    eje.set_ylabel('Gasto (€)')
    eje.yaxis.set_major_formatter(FuncFormatter(_formatear_euros))
    figura.tight_layout()

    buffer: BytesIO = BytesIO()
    figura.savefig(buffer, format='png', bbox_inches='tight')
    plt.close(figura)
    buffer.seek(0)
    return buffer


#----| Gráfico de gasto por categoría
def grafico_gasto_por_categoria(
        filas: List[Dict[str, Any]],
        fecha_desde: str,
        fecha_hasta: str) -> Optional[BytesIO]:
    """Genera un gráfico horizontal con el gasto por categoría.

    Args:
        filas: Gastos con categoría e importe total.
        fecha_desde: Inicio del rango de fechas.
        fecha_hasta: Fin del rango de fechas.
    Returns:
        Imagen PNG en memoria, o None si no hay filas.
    """
    if not filas:
        return None

    filas_ordenadas: List[Dict[str, Any]] = sorted(
        filas,
        key=lambda fila: float(fila.get('total') or 0),
        reverse=True,
    )
    categorias: List[str] = [
        str(fila.get('categoria', '')) for fila in filas_ordenadas
    ]
    totales: List[float] = [
        float(fila.get('total') or 0) for fila in filas_ordenadas
    ]
    figura, eje = plt.subplots(
        figsize=(8, max(4, 0.45 * len(categorias) + 1.5)),
    )
    eje.barh(categorias, totales)
    eje.invert_yaxis()
    eje.set_title(
        f'Gasto por categoría ({fecha_desde} a {fecha_hasta})',
    )
    eje.set_xlabel('Gasto (€)')
    eje.set_ylabel('Categoría')
    eje.xaxis.set_major_formatter(FuncFormatter(_formatear_euros))
    figura.tight_layout()

    buffer: BytesIO = BytesIO()
    figura.savefig(buffer, format='png', bbox_inches='tight')
    plt.close(figura)
    buffer.seek(0)
    return buffer


#----| Gráfico de gasto por establecimiento
def grafico_gasto_por_establecimiento(
        filas: List[Dict[str, Any]],
        fecha_desde: str,
        fecha_hasta: str) -> Optional[BytesIO]:
    """Genera un gráfico horizontal con el gasto por establecimiento.

    Args:
        filas: Gastos con establecimiento e importe total.
        fecha_desde: Inicio del rango de fechas.
        fecha_hasta: Fin del rango de fechas.
    Returns:
        Imagen PNG en memoria, o None si no hay filas.
    """
    if not filas:
        return None

    filas_ordenadas: List[Dict[str, Any]] = sorted(
        filas,
        key=lambda fila: float(fila.get('total') or 0),
        reverse=True,
    )
    establecimientos: List[str] = [
        str(fila.get('establecimiento', '')) for fila in filas_ordenadas
    ]
    totales: List[float] = [
        float(fila.get('total') or 0) for fila in filas_ordenadas
    ]
    figura, eje = plt.subplots(
        figsize=(8, max(4, 0.45 * len(establecimientos) + 1.5)),
    )
    eje.barh(establecimientos, totales)
    eje.invert_yaxis()
    eje.set_title(
        f'Gasto por establecimiento ({fecha_desde} a {fecha_hasta})',
    )
    eje.set_xlabel('Gasto (€)')
    eje.set_ylabel('Establecimiento')
    eje.xaxis.set_major_formatter(FuncFormatter(_formatear_euros))
    figura.tight_layout()

    buffer: BytesIO = BytesIO()
    figura.savefig(buffer, format='png', bbox_inches='tight')
    plt.close(figura)
    buffer.seek(0)
    return buffer
