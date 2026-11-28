"""Funciones puras para formatear resultados de servicios"""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Any, Dict, List
#--| Mis imports

## -- ## -- ## -- ## --| FUNCIONES|-- ## -- ## -- ## -- ##
#----| Formatear importe
def _formatear_importe(importe: Any) -> str:
    """Convierte un importe a texto con dos decimales y formato español.

    Args:
        importe: Valor numérico del importe.
    Returns:
        Importe con separador decimal español.
    """
    importe_formateado: str = f'{float(importe or 0):,.2f}'
    return (
        importe_formateado
        .replace(',', 'X')
        .replace('.', ',')
        .replace('X', '.')
    )


#----| Resumir ticket
def resumen_ticket(resultado: Dict[str, Any]) -> str:
    """Formatea el resultado de procesar un ticket.

    Args:
        resultado: Resultado devuelto por procesar_ticket.
    Returns:
        Resumen breve del ticket o aviso de duplicado.
    """
    if resultado.get('duplicado') is True:
        return str(resultado.get('aviso') or 'Este ticket ya fue procesado.')

    resumen: str = (
        f"Ticket de {resultado.get('establecimiento', 'desconocido')}: "
        f"{_formatear_importe(resultado.get('importe_total'))} €. "
        f"Líneas guardadas: {resultado.get('lineas_guardadas', 0)}, "
        f"Sin producto: {resultado.get('lineas_sin_producto', 0)}, "
        f"Sin medida: {resultado.get('lineas_sin_medida', 0)}."
    )
    avisos: List[str] = []
    descuadre: float = float(resultado.get('descuadre') or 0)
    if descuadre > 0:
        avisos.append(f'⚠️ No cuadra por {_formatear_importe(descuadre)} €.')
    if resultado.get('estado') == 'revisar':
        avisos.append('⚠️ Queda marcado para revisión manual.')
    if avisos:
        resumen += '\n' + '\n'.join(avisos)
    return resumen


#----| Resumir clasificación
def resumen_clasificacion(resultado: Dict[str, int]) -> str:
    """Formatea el resultado de clasificar líneas pendientes.

    Args:
        resultado: Cantidades de grupos procesados, líneas asignadas y fallos.
    Returns:
        Resumen de la clasificación.
    """
    grupos_procesados: int = resultado.get('grupos_procesados', 0)
    lineas_asignadas: int = resultado.get('lineas_asignadas', 0)
    grupos_fallidos: int = resultado.get('grupos_fallidos', 0)
    if not grupos_procesados and not lineas_asignadas and not grupos_fallidos:
        return 'No hay nada pendiente.'
    return (
        f'Grupos procesados: {grupos_procesados}; '
        f'líneas asignadas: {lineas_asignadas}; '
        f'grupos fallidos: {grupos_fallidos}.'
    )


#----| Listar tickets por revisar
def lista_tickets_revisar(filas: List[Dict[str, Any]]) -> str:
    """Formatea los tickets pendientes de revisión.

    Args:
        filas: Tickets con identificador, fecha, establecimiento e importe.
    Returns:
        Lista numerada de tickets o mensaje si está vacía.
    """
    if not filas:
        return 'No hay tickets por revisar.'
    lineas: List[str] = []
    for indice, fila in enumerate(filas, start=1):
        lineas.append(
            f"{indice}. #{fila.get('id_transaccion')} - "
            f"{fila.get('fecha_hora')} - {fila.get('nombre_establecimiento')} - "
            f"{_formatear_importe(fila.get('importe_total'))} €"
        )
    return '\n'.join(lineas)


#----| Formatear gasto mensual
def texto_gasto_mensual(filas: List[Dict[str, Any]]) -> str:
    """Formatea los gastos agrupados por mes y el total del periodo.

    Args:
        filas: Gastos con mes e importe total.
    Returns:
        Lista de importes mensuales y total.
    """
    lineas: List[str] = [
        f"{fila.get('mes')}: {_formatear_importe(fila.get('total'))} €"
        for fila in filas
    ]
    total_periodo: float = sum(
        float(fila.get('total') or 0) for fila in filas
    )
    lineas.append(
        f'Total del periodo: {_formatear_importe(total_periodo)} €'
    )
    return '\n'.join(lineas)


#----| Formatear gasto por categoría
def texto_gasto_por_categoria(
        filas: List[Dict[str, Any]],
        fecha_desde: str,
        fecha_hasta: str) -> str:
    """Formatea los gastos por categoría ordenados de mayor a menor.

    Args:
        filas: Gastos con categoría e importe total.
        fecha_desde: Inicio del rango de fechas.
        fecha_hasta: Fin del rango de fechas.
    Returns:
        Gastos por categoría con el rango indicado.
    """
    filas_ordenadas: List[Dict[str, Any]] = sorted(
        filas,
        key=lambda fila: float(fila.get('total') or 0),
        reverse=True,
    )
    cabecera: str = (
        f'Gastos por categoría ({fecha_desde} a {fecha_hasta}):'
    )
    lineas: List[str] = [cabecera]
    if not filas_ordenadas:
        lineas.append('Sin datos.')
    for fila in filas_ordenadas:
        lineas.append(
            f"{fila.get('categoria')}: "
            f"{_formatear_importe(fila.get('total'))} €"
        )
    return '\n'.join(lineas)


#----| Formatear gasto por establecimiento
def texto_gasto_por_establecimiento(
        filas: List[Dict[str, Any]],
        fecha_desde: str,
        fecha_hasta: str) -> str:
    """Formatea los gastos por establecimiento ordenados de mayor a menor.

    Args:
        filas: Gastos con establecimiento e importe total.
        fecha_desde: Inicio del rango de fechas.
        fecha_hasta: Fin del rango de fechas.
    Returns:
        Gastos por establecimiento con el rango indicado.
    """
    filas_ordenadas: List[Dict[str, Any]] = sorted(
        filas,
        key=lambda fila: float(fila.get('total') or 0),
        reverse=True,
    )
    lineas: List[str] = [
        f'Gastos por establecimiento ({fecha_desde} a {fecha_hasta}):',
    ]
    if not filas_ordenadas:
        lineas.append('Sin datos.')
    for fila in filas_ordenadas:
        lineas.append(
            f"{fila.get('establecimiento')}: "
            f"{_formatear_importe(fila.get('total'))} €"
        )
    return '\n'.join(lineas)


#----| Listar pendientes de verificación
def lista_pendientes_verificacion(filas: List[Dict[str, Any]]) -> str:
    """Formatea alias y productos pendientes de verificación.

    Args:
        filas: Elementos pendientes con tipo, identificador y datos asociados.
    Returns:
        Lista numerada o mensaje si no hay elementos pendientes.
    """
    if not filas:
        return 'No hay nada pendiente de verificar.'
    lineas: List[str] = []
    for indice, fila in enumerate(filas, start=1):
        if fila.get('tipo') == 'alias':
            establecimiento: str = (
                str(fila.get('nombre_establecimiento'))
                if fila.get('nombre_establecimiento') is not None
                else 'cualquiera'
            )
            lineas.append(
                f'{indice}. Alias #{fila.get("id_alias")}: '
                f'"{fila.get("alias")}" -> {fila.get("nombre_estandar")}; '
                f'establecimiento: {establecimiento}; '
                f'confianza: {fila.get("confianza")}'
            )
        elif fila.get('tipo') == 'producto':
            categoria: str = (
                str(fila.get('nombre_categoria'))
                if fila.get('nombre_categoria') is not None
                else 'sin categoría'
            )
            lineas.append(
                f'{indice}. Producto #{fila.get("id_producto")}: '
                f'{fila.get("nombre_estandar")} '
                f'({fila.get("unidad_base")}); categoría: {categoria}'
            )
    return '\n'.join(lineas) if lineas else 'No hay nada pendiente de verificar.'
