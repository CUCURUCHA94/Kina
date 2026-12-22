"""Seleccion de periodos y presentacion de estadisticas."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Any
import asyncio
import time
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
    CADUCIDAD_MENU_SEGUNDOS,
    logger,
)
from src.bot.menu_handlers.shared import (
    _editar,
)



#----| Mostrar los periodos de un informe
async def _mostrar_periodos(query: Any, informe: str) -> None:
    etiquetas = {
        'm:expense': ('Gasto mensual', 'gasto'),
        'm:category': ('Gasto por categoría', 'cat'),
        'm:store': ('Gasto por establecimiento', 'est'),
    }
    if informe not in etiquetas:
        raise ValueError(f'Informe no disponible: {informe}')
    etiqueta, prefijo = etiquetas[informe]
    periodos = [(3, '3 meses'), (6, '6 meses'), (12, 'Año')]
    if informe != 'm:expense':
        periodos.insert(0, (0, 'Este mes'))
    filas = [[InlineKeyboardButton(titulo, callback_data=f'm:per:{prefijo}:{meses}')]
             for meses, titulo in periodos]
    filas.append([InlineKeyboardButton(
        'Otro periodo…',
        callback_data=f'm:periodo:custom:{prefijo}',
    )])
    filas.append([InlineKeyboardButton(
        '‹ Estadísticas', callback_data='m:stats',
    )])
    await _editar(query, f'{etiqueta}: selecciona el periodo', InlineKeyboardMarkup(filas))


#----| Pedir un periodo personalizado
async def _iniciar_periodo_personalizado(
        query: Any,
        context: Any,
        prefijo: str) -> None:
    informes = {
        'gasto': ('Gasto mensual', 'gasto'),
        'cat': ('Gasto por categoría', 'cat'),
        'est': ('Gasto por establecimiento', 'est'),
    }
    if prefijo not in informes or context.user_data is None:
        raise ValueError('Informe no disponible')
    if query.message is None:
        return
    etiqueta, informe = informes[prefijo]
    context.user_data['menu_periodo'] = {
        'informe': informe,
        'chat_id': query.message.chat_id,
        'message_id': query.message.message_id,
        'expira_en': time.time() + CADUCIDAD_MENU_SEGUNDOS,
    }
    await _editar(
        query,
        f'{etiqueta}: escribe el número de meses que quieres consultar.',
        InlineKeyboardMarkup([[
            InlineKeyboardButton(
                '‹ Periodos', callback_data=f'm:periodo:back:{prefijo}',
            ),
        ]]),
    )


#----| Preparar los datos y el gráfico de un informe
async def _datos_informe(
        informe: str, meses: int) -> tuple[str, Any]:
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
    elif informe == 'est':
        filas, desde, hasta = await _datos_gastos_establecimiento(
            None if meses == 0 else meses,
        )
        texto = texto_gasto_por_establecimiento(filas, desde, hasta)
        grafico = lambda: graficos.grafico_gasto_por_establecimiento(
            filas, desde, hasta,
        )
    else:
        raise ValueError(f'Informe no disponible: {informe}')
    return texto, grafico


#----| Ejecutar un informe para el periodo seleccionado
async def _ejecutar_informe(query: Any, informe: str, meses: int) -> None:
    mensaje = query.message if isinstance(query.message, Message) else None
    texto, grafico = await _datos_informe(informe, meses)
    await _editar(
        query,
        texto,
        InlineKeyboardMarkup([[
            InlineKeyboardButton(
                '‹ Periodos', callback_data=f'm:periodos:{informe}',
            ),
        ]]),
    )
    try:
        imagen = await asyncio.to_thread(grafico)
        if imagen and mensaje is not None:
            await mensaje.reply_photo(photo=imagen)
    except Exception:
        logger.exception('No se pudo generar el gráfico del informe')


#----| Mostrar un informe de periodo personalizado
async def _ejecutar_periodo_personalizado(
        context: Any,
        estado: dict[str, Any],
        meses: int) -> None:
    texto, grafico = await _datos_informe(estado['informe'], meses)
    await context.bot.edit_message_text(
        chat_id=estado['chat_id'],
        message_id=estado['message_id'],
        text=texto,
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton(
                '‹ Periodos',
                callback_data=f'm:periodos:{estado["informe"]}',
            ),
        ]]),
    )
    try:
        imagen = await asyncio.to_thread(grafico)
        if imagen:
            await context.bot.send_photo(
                chat_id=estado['chat_id'], photo=imagen,
            )
    except Exception:
        logger.exception('No se pudo generar el gráfico del informe')
