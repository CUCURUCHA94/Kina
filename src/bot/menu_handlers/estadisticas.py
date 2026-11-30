"""Seleccion de periodos y presentacion de estadisticas."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Any
import asyncio
#--| Terceros
from telegram import Message, InlineKeyboardMarkup, InlineKeyboardButton
#--| Mis imports
from src.bot import graficos
from src.bot.formateo import (
    texto_gasto_mensual,
    texto_gasto_por_categoria,
    texto_gasto_por_establecimiento,
)
from src.bot.handlers.estadisticas import (
    _datos_gasto_mensual,
    _datos_gastos_categoria,
    _datos_gastos_establecimiento,
)
from src.bot.menu_handlers.shared import (
    logger,
)
from src.bot.menu_handlers.shared import (
    _editar,
    _teclado_volver_menu,
)



#----| Mostrar los periodos de un informe
async def _mostrar_periodos(query: Any, informe: str) -> None:
    etiqueta = {'m:expense': 'Gasto mensual', 'm:category': 'Por categoría',
                'm:store': 'Por establecimiento'}[informe]
    prefijo = {'m:expense': 'gasto', 'm:category': 'cat', 'm:store': 'est'}[informe]
    periodos = [(3, '3 meses'), (6, '6 meses'), (12, 'Año')]
    if informe != 'm:expense':
        periodos.insert(0, (0, 'Este mes'))
    filas = [[InlineKeyboardButton(titulo, callback_data=f'm:per:{prefijo}:{meses}')]
             for meses, titulo in periodos]
    filas.append([InlineKeyboardButton('‹ Volver', callback_data='m:stats')])
    await _editar(query, f'{etiqueta}: selecciona el periodo', InlineKeyboardMarkup(filas))


#----| Ejecutar un informe para el periodo seleccionado
async def _ejecutar_informe(query: Any, informe: str, meses: int) -> None:
    mensaje = query.message if isinstance(query.message, Message) else None
    if informe == 'gasto':
        filas = await _datos_gasto_mensual(meses)
        texto = texto_gasto_mensual(filas)
        grafico = lambda: graficos.grafico_gasto_mensual(filas)
    elif informe == 'cat':
        filas, desde, hasta = await _datos_gastos_categoria(
            None if meses == 0 else meses,
        )
        texto = texto_gasto_por_categoria(filas, desde, hasta)
        grafico = lambda: graficos.grafico_gasto_por_categoria(
            filas, desde, hasta,
        )
    else:
        filas, desde, hasta = await _datos_gastos_establecimiento(
            None if meses == 0 else meses,
        )
        texto = texto_gasto_por_establecimiento(filas, desde, hasta)
        grafico = lambda: graficos.grafico_gasto_por_establecimiento(
            filas, desde, hasta,
        )
    await _editar(query, texto, _teclado_volver_menu([]))
    try:
        imagen = await asyncio.to_thread(grafico)
        if imagen and mensaje is not None:
            await mensaje.reply_photo(photo=imagen)
    except Exception:
        logger.exception('No se pudo generar el gráfico del informe')
