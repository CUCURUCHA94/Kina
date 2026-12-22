"""Funciones puras para formatear resultados de servicios"""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date, datetime
from typing import Any, Dict, List, Tuple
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


#----| Formatear borrador de compra
def formatear_borrador(borrador: Dict[str, Any]) -> str:
    """Muestra los campos de una compra manual y señala los datos ausentes."""
    campos = (
        ('Producto', 'producto'),
        ('Establecimiento', 'establecimiento'),
        ('Importe', 'importe_total'),
        ('Cantidad', 'cantidad'),
        ('Unidad', 'unidad'),
        ('Fecha', 'fecha'),
    )
    lineas: List[str] = []
    for etiqueta, campo in campos:
        valor = borrador.get(campo)
        if valor is None or (
                isinstance(valor, str) and not valor.strip()):
            texto = '❓'
        elif campo == 'importe_total':
            texto = f'{_formatear_importe(valor)} €'
        elif campo == 'cantidad':
            texto = f'{float(valor):g}'.replace('.', ',')
        else:
            texto = str(valor)
        lineas.append(f'{etiqueta}: {texto}')
    return '\n'.join(lineas)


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
    if resultado.get('fecha_estimada') is True:
        avisos.append(
            "⚠️ Sin fecha en el ticket, he usado hoy. Reenvía con "
            "'fecha AAAA-MM-DD' en el pie si no es correcta."
        )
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
        importe_total = float(fila.get('importe_total') or 0)
        suma_lineas = float(fila.get('suma_lineas') or 0)
        diferencia = abs(importe_total - suma_lineas)
        lineas.append(
            f"{indice}. #{fila.get('id_transaccion')} - "
            f"{fila.get('fecha_hora')} - {fila.get('nombre_establecimiento')} - "
            f"total {_formatear_importe(importe_total)} € - "
            f"líneas {_formatear_importe(suma_lineas)} € - "
            f"diferencia {_formatear_importe(diferencia)} €"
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
def lista_pendientes_con_ids(
        filas: List[Dict[str, Any]],
        pagina: int = 0) -> Tuple[str, List[int]]:
    """Formatea una página de pendientes y devuelve sus identificadores.

    Args:
        filas: Elementos de la página con tipo, identificador y datos.
        pagina: Índice de página empezando en cero.
    Returns:
        Texto compacto y los identificadores en el orden mostrado.
    """
    if not filas:
        return 'No hay nada pendiente de verificar.', []

    lineas: List[str] = []
    ids: List[int] = []
    for indice, fila in enumerate(filas, start=1):
        if fila.get('tipo') == 'alias':
            lineas.append(
                f'{indice} · {fila.get("alias")} → '
                f'{fila.get("nombre_estandar")} '
                f'({fila.get("unidad_base") or "?"})'
            )
            ids.append(int(fila['id_alias']))
        elif fila.get('tipo') == 'producto':
            lineas.append(
                f'{indice} · {fila.get("nombre_estandar")} '
                f'({fila.get("unidad_base") or "?"})'
            )
            ids.append(int(fila['id_producto']))

    if not lineas:
        return 'No hay nada pendiente de verificar.', []
    texto: str = (
        ('Alias pendientes de verificar (alias del ticket → producto)'
         if all(fila.get('tipo') == 'alias' for fila in filas)
         else 'Productos pendientes de verificar')
        + f'\nPágina {pagina + 1}\n' + '\n'.join(lineas)
    )
    return texto, ids


def lista_lineas_sin_medida(
        filas: List[Dict[str, Any]], pagina: int = 0) -> str:
    """Formatea una página de líneas que esperan una medida."""
    if not filas:
        return 'No hay líneas pendientes de medida.'
    lineas = [
        f"{indice + 1 + pagina * 5}. {fila.get('nombre_original_ticket')} — "
        f"{fila.get('nombre_producto') or 'Sin producto'} "
        f"(pagado {_formatear_importe(fila.get('importe_linea'))} €)"
        for indice, fila in enumerate(filas)
    ]
    return 'Líneas sin medida\n' + f'Página {pagina + 1}\n' + '\n'.join(lineas)


def texto_tarjeta_sin_medida(fila: Dict[str, Any]) -> str:
    """Formatea el detalle de una línea pendiente de medida."""
    fecha = fila.get('fecha_ticket')
    if isinstance(fecha, (date, datetime)):
        fecha = fecha.strftime('%Y-%m-%d %H:%M')
    return (
        f"Línea del ticket: {fila.get('nombre_original_ticket')}\n"
        f"Producto: {fila.get('nombre_producto') or 'Sin producto'}\n"
        f"Importe pagado: {_formatear_importe(fila.get('importe_linea'))} €\n"
        f"Establecimiento: {fila.get('establecimiento') or 'Sin establecimiento'}\n"
        f"Fecha: {fecha or 'Sin fecha'}"
    )


def lista_pendientes_verificacion(
        filas: List[Dict[str, Any]],
        pagina: int = 0) -> str:
    """Formatea una página compacta de pendientes de verificación."""
    return lista_pendientes_con_ids(filas, pagina)[0]
