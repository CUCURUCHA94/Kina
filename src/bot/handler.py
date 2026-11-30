"""Manejadores asíncronos de comandos y mensajes del bot de Telegram."""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import asyncio
import logging
import math
import re
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Callable, Optional
#--| Terceros
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.bot.formateo import (
    formatear_borrador,
    lista_lineas_sin_medida as formatear_lista_lineas_sin_medida,
    lista_pendientes_con_ids,
    lista_tickets_revisar,
    resumen_clasificacion,
    resumen_ticket,
    texto_gasto_mensual,
    texto_gasto_por_categoria,
    texto_gasto_por_establecimiento,
    texto_tarjeta_sin_medida,
)
from src.bot.menu import TEXTO_AYUDA
from src.database.conexdb import gestionar_conexion
from src.database.transacciones import listar_transacciones_revisar
from src.database.catalogo import (
    fusionar_categorias,
    fusionar_productos,
    guardar_formato_alias,
    listar_alias_pendientes,
    listar_productos_pendientes,
    obtener_formato_alias,
    ultima_medida_alias,
)
from src.database.tickets_pendientes import (
    crear_pendiente,
    marcar_procesado,
    obtener_pendiente,
)
from src.database.transacciones import (
    aplicar_medida_linea,
    descartar_medida_linea,
    listar_lineas_sin_medida,
    listar_lineas_sin_medida_todas,
    obtener_linea_sin_medida,
    recalcular_lineas_alias,
)
from src.servicios.analisis import (
    gasto_por_categoria,
    gasto_por_establecimiento,
    gasto_por_mes,
)
from src.servicios.normalizacion import normalizar_texto
from src.servicios.pendientes import (
    buscar_producto_revision,
    clasificar_pendientes,
    crear_producto_revision,
    reasignar_alias,
)
from src.servicios.revision import (
    actualizar_categoria_producto,
    actualizar_unidad_producto,
    crear_categoria,
    listar_categorias,
    listar_pendientes_verificacion,
    listar_productos_similares,
    marcar_verificado,
    obtener_detalle_pendiente,
    renombrar_categoria,
    renombrar_producto,
)
from src.servicios.compra_manual import (
    actualizar_campo,
    guardar_compra,
    interpretar_compra,
    resolver_borrador,
)
from src.servicios.precios import responder_consulta
from src.servicios.tickets_pendientes import (
    procesar_pendiente,
    reintentar_pendientes,
)
from src.utils.logger import logger_personalizado
from src.bot import graficos

#----| Logger personalizado
# pylint: disable=unused-argument
logger: logging.Logger = logger_personalizado('bot-handler', 'handler.log')
CADUCIDAD_ESTADO_SEGUNDOS = 1800
_lock_clasificar = asyncio.Lock()
_tickets_aviso_agotado: set[int] = set()


## -- ## -- ## -- ## --| FUNCIONES AUXILIARES|-- ## -- ## -- ## -- ##
def _obtener_user_data(context: ContextTypes.DEFAULT_TYPE) -> dict[str, Any]:
    """Obtiene el diccionario user_data del contexto garantizando que no sea None."""
    if context.user_data is None:
        logger.warning('[BOT] El contexto no contiene user_data; se usará un estado vacío')
        return {}
    return context.user_data


#----| Responder en trozos para evitar límite de Telegram
async def _responder_en_trozos(
        update: Update,
        texto: str,
        limite: int = 4000) -> None:
    """Envía un texto largo en varios mensajes sin cortar líneas.

    Args:
        update: Objeto Update de Telegram.
        texto: Texto completo a enviar.
        limite: Longitud máxima de cada trozo (por defecto 4000).
    """
    if not texto or update.message is None:
        return
    mensaje = update.message
    lineas: list[str] = texto.splitlines(keepends=True)
    trozo_actual: list[str] = []
    longitud_actual: int = 0

    for linea in lineas:
        if longitud_actual + len(linea) > limite and trozo_actual:
            await mensaje.reply_text(''.join(trozo_actual))
            trozo_actual = []
            longitud_actual = 0
        trozo_actual.append(linea)
        longitud_actual += len(linea)

    if trozo_actual:
        await mensaje.reply_text(''.join(trozo_actual))


async def _editar_mensaje_seguro(
        destino: Any,
        texto: str,
        reply_markup: Optional[InlineKeyboardMarkup] = None,
        **kwargs: Any) -> None:
    """Edita un mensaje ignorando el error 'Message is not modified'."""
    try:
        if kwargs:
            await destino.edit_message_text(
                text=texto,
                reply_markup=reply_markup,
                **kwargs,
            )
        else:
            await destino.edit_message_text(
                texto,
                reply_markup=reply_markup,
            )
    except BadRequest as error:
        if 'Message is not modified' in str(error):
            return
        raise


def _limpiar_espera_nombre(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Limpia el estado de revisión si esperaba el nombre de un producto."""
    user_data = _obtener_user_data(context)
    estado: dict[str, Any] = user_data.get('pendientes_revision', {})
    if estado.get('stage') == 'await_product_name':
        user_data.pop('pendientes_revision', None)


def _estado_caducado(estado: dict[str, Any]) -> bool:
    """Indica si un flujo interactivo ha superado su tiempo de vida."""
    return (
        not estado
        or float(estado.get('expira_en', 0)) <= time.time()
    )


def _renovar_estado(estado: dict[str, Any]) -> None:
    estado['expira_en'] = time.time() + CADUCIDAD_ESTADO_SEGUNDOS


def _crear_descargador(
        bot: Any, loop: asyncio.AbstractEventLoop) -> Callable[[str], bytes]:
    """Adapta la descarga asíncrona de Telegram a la API síncrona del servicio."""
    async def descargar_async(file_id: str) -> bytes:
        archivo = await bot.get_file(file_id)
        contenido = await archivo.download_as_bytearray()
        return bytes(contenido)

    def descargar(file_id: str) -> bytes:
        return asyncio.run_coroutine_threadsafe(
            descargar_async(file_id), loop,
        ).result()

    return descargar


def _reasignar_alias_y_recalcular(
        id_alias: int, id_producto: int) -> dict[str, Any]:
    resultado = reasignar_alias(id_alias, id_producto)
    recalcular_lineas_alias(id_alias)
    return resultado


def _lineas_a_preguntar_por_medida(
        id_transaccion: int,
        omitidas: Optional[list[int]] = None) -> list[dict[str, Any]]:
    """Obtiene alias sin formato o variables y su última medida conocida."""
    filas = listar_lineas_sin_medida(id_transaccion)
    resultado: list[dict[str, Any]] = []
    omitidas_set = set(omitidas or [])
    for fila in filas:
        id_alias = fila.get('id_alias')
        if id_alias is None or int(fila['id_linea']) in omitidas_set:
            continue
        formato = obtener_formato_alias(int(id_alias))
        modo = formato.get('formato_modo') if formato else None
        if modo not in (None, 'variable'):
            continue
        linea = dict(fila)
        linea['ultima_medida'] = ultima_medida_alias(int(id_alias))
        resultado.append(linea)
    return resultado


def _teclado_medidas(
        lineas: list[dict[str, Any]],
        id_transaccion: int,
        pagina: int,
        total_paginas: int) -> InlineKeyboardMarkup:
    botones: list[list[InlineKeyboardButton]] = []
    for linea in lineas:
        id_linea = int(linea['id_linea'])
        ultima = linea.get('ultima_medida')
        if ultima is not None:
            cantidad = _formatear_cantidad(ultima['cantidad_medida'])
            unidad = str(ultima['unidad_base'])
            botones.append([InlineKeyboardButton(
                f'Usar el anterior ({cantidad} {unidad})',
                callback_data=(
                    f'med:prev:{id_transaccion}:{id_linea}'
                ),
            )])
        botones.append([
            InlineKeyboardButton(
                'Nuevo', callback_data=f'med:new:{id_transaccion}:{id_linea}',
            ),
            InlineKeyboardButton(
                'Sin peso',
                callback_data=f'med:none:{id_transaccion}:{id_linea}',
            ),
        ])
    navegacion: list[InlineKeyboardButton] = []
    if pagina > 0:
        navegacion.append(InlineKeyboardButton(
            '‹ Anterior',
            callback_data=f'med:page:{id_transaccion}:{pagina - 1}',
        ))
    if pagina + 1 < total_paginas:
        navegacion.append(InlineKeyboardButton(
            'Siguiente ›',
            callback_data=f'med:page:{id_transaccion}:{pagina + 1}',
        ))
    if navegacion:
        botones.append(navegacion)
    return InlineKeyboardMarkup(botones)


async def _mostrar_pagina_medidas(
        destino: Any,
        id_transaccion: int,
        pagina: int,
        user_data: dict[str, Any],
        mensaje_nuevo: bool = False,
        chat_id: Optional[int] = None,
        nota: Optional[str] = None) -> None:
    estado_pagina = user_data.get(f'medidas:{id_transaccion}', {})
    lineas = await asyncio.to_thread(
        _lineas_a_preguntar_por_medida,
        id_transaccion,
        estado_pagina.get('omitidas', []),
    )
    paginas = max(1, (len(lineas) + 4) // 5)
    pagina = max(0, min(pagina, paginas - 1))
    lineas_pagina = lineas[pagina * 5:(pagina + 1) * 5]
    if not lineas_pagina:
        texto = 'No quedan líneas pendientes de medida.'
        teclado = None
    else:
        texto = '\n'.join(
            f"{indice + 1 + pagina * 5}. "
            f"{linea.get('nombre_original_ticket') or 'Línea'} "
            f"({linea.get('importe_linea', 0)} €)"
            for indice, linea in enumerate(lineas_pagina)
        )
        if nota:
            texto = f'{nota}\n\n{texto}'
        teclado = _teclado_medidas(
            lineas_pagina, id_transaccion, pagina, paginas,
        )
    if mensaje_nuevo:
        await destino.send_message(
            chat_id=chat_id, text=texto, reply_markup=teclado,
        )
    else:
        await _editar_mensaje_seguro(destino, texto, teclado)
    user_data[f'medidas:{id_transaccion}'] = {
        'pagina': pagina,
        'omitidas': estado_pagina.get('omitidas', []),
        'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
    }


async def _preguntar_medidas(
        bot: Any,
        chat_id: int,
        id_transaccion: Optional[int],
        context: ContextTypes.DEFAULT_TYPE) -> None:
    if id_transaccion is None:
        return
    lineas = await asyncio.to_thread(
        _lineas_a_preguntar_por_medida,
        id_transaccion,
    )
    if not lineas:
        return
    await _mostrar_pagina_medidas(
        bot, id_transaccion, 0, _obtener_user_data(context), True, chat_id,
    )


async def _manejar_callback_compra(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        partes: list[str]) -> None:
    user_data = _obtener_user_data(context)
    estado: dict[str, Any] = user_data.get('compra_manual', {})
    if _estado_caducado(estado):
        user_data.pop('compra_manual', None)
        await query.answer('Estado caducado. Inicia de nuevo con /compra.',
                           show_alert=True)
        return
    if len(partes) < 3 or partes[1] != estado.get('token'):
        await query.answer('Esta vista previa ya caducó.', show_alert=True)
        return
    await query.answer()
    accion = partes[2]
    if accion == 'cancel':
        user_data.pop('compra_manual', None)
        await _editar_mensaje_seguro(
            context.bot, 'Compra cancelada.',
            chat_id=estado['chat_id'], message_id=estado['message_id'],
        )
        return
    if accion == 'edit' and estado.get('stage') == 'preview':
        estado['stage'] = 'edit_menu'
        _renovar_estado(estado)
        await _editar_mensaje_seguro(
            context.bot, '¿Qué campo quieres editar?',
            _teclado_editar_compra(str(estado['token'])),
            chat_id=estado['chat_id'], message_id=estado['message_id'],
        )
        return
    if accion == 'field' and len(partes) == 4:
        campo = partes[3]
        if campo not in (
                'producto', 'establecimiento', 'importe_total',
                'cantidad', 'fecha'):
            await _editar_mensaje_seguro(query, 'Campo no válido.')
            return
        estado['campo'] = campo
        estado['stage'] = 'await_field'
        _renovar_estado(estado)
        await _editar_mensaje_seguro(
            context.bot, f'Escribe el nuevo valor para {campo}:',
            chat_id=estado['chat_id'], message_id=estado['message_id'],
        )
        return
    if accion == 'preview':
        resuelto = await asyncio.to_thread(
            resolver_borrador, estado['borrador'],
        )
        if resuelto is not None:
            estado['borrador'] = resuelto
        estado['stage'] = 'preview'
        await _mostrar_borrador_compra(context, estado)
        return
    if accion == 'save' and estado.get('stage') == 'preview':
        try:
            resuelto = await asyncio.to_thread(
                resolver_borrador, estado['borrador'],
            )
            borrador = resuelto or estado['borrador']
            id_transaccion = await asyncio.to_thread(guardar_compra, borrador)
        except Exception:
            logger.exception('[BOT] No se pudo guardar la compra manual')
            await context.bot.send_message(
                chat_id=estado['chat_id'],
                text=(
                    'No se pudo guardar la compra. La vista previa sigue '
                    'disponible para volver a intentarlo.'
                ),
            )
            return
        user_data.pop('compra_manual', None)
        await _editar_mensaje_seguro(
            context.bot, f'Compra guardada (#{id_transaccion}).',
            chat_id=estado['chat_id'], message_id=estado['message_id'],
        )
        return
    await _editar_mensaje_seguro(
        query, 'Acción no disponible en este estado.',
    )


async def _manejar_callback_formato(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        partes: list[str]) -> None:
    user_data = _obtener_user_data(context)
    estado: dict[str, Any] = user_data.get('pendientes_revision', {})
    if _estado_caducado(estado):
        user_data.pop('pendientes_revision', None)
        await query.answer(
            'Estado caducado. Abre de nuevo /pendientes.',
            show_alert=True,
        )
        return
    if estado.get('tipo') != 'alias':
        await query.answer('El formato solo se configura para alias.',
                           show_alert=True)
        return
    id_alias = int(estado['id_item'])
    if len(partes) >= 3 and partes[2].isdigit():
        if int(partes[2]) != id_alias:
            await query.answer('Esta tarjeta ya caducó.', show_alert=True)
            return
    await query.answer()
    accion = partes[1] if len(partes) > 1 else ''
    if accion == 'open':
        estado['stage'] = 'format_mode'
        _renovar_estado(estado)
        await _editar_mensaje_seguro(
            query,
            'Selecciona el formato del alias:',
            InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        'Fijo', callback_data=f'fmt:mode:{id_alias}:fijo',
                    ),
                    InlineKeyboardButton(
                        'Variable',
                        callback_data=f'fmt:mode:{id_alias}:variable',
                    ),
                ],
                [InlineKeyboardButton(
                    '‹ Volver', callback_data=f'fmt:back:{id_alias}',
                )],
            ]),
        )
        return
    if accion == 'back':
        await _mostrar_detalle_alias(query, context, estado)
        return
    if accion == 'mode' and len(partes) == 4:
        if estado.get('stage') != 'format_mode':
            return
        modo = partes[3]
        if modo == 'variable':
            guardado = await asyncio.to_thread(
                guardar_formato_alias, id_alias, 'variable',
            )
            if not guardado:
                raise RuntimeError('No se pudo guardar el formato variable')
            await _mostrar_detalle_alias(query, context, estado)
            return
        if modo == 'fijo':
            estado['stage'] = 'await_format_quantity'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(
                query,
                'Escribe la cantidad fija del alias:',
                InlineKeyboardMarkup([[
                    InlineKeyboardButton(
                        '‹ Volver', callback_data=f'fmt:back:{id_alias}',
                    ),
                ]]),
            )
            return
    if accion == 'unit' and len(partes) == 4:
        if estado.get('stage') != 'format_unit':
            return
        unidad = partes[3]
        cantidad = estado.get('formato_cantidad')
        if unidad not in ('kg', 'l', 'ud') or cantidad is None:
            raise ValueError('Unidad o cantidad de formato no válida')
        guardado = await asyncio.to_thread(
            guardar_formato_alias, id_alias, 'fijo', cantidad, unidad,
        )
        if not guardado:
            raise RuntimeError('No se pudo guardar el formato fijo')
        await asyncio.to_thread(recalcular_lineas_alias, id_alias)
        await _mostrar_detalle_alias(query, context, estado)
        return
    await _editar_mensaje_seguro(
        query, 'Acción no disponible en este estado.',
    )


async def _manejar_callback_medida(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        partes: list[str]) -> None:
    user_data = _obtener_user_data(context)
    if len(partes) > 2 and partes[1] == 'page':
        id_transaccion, pagina = int(partes[2]), int(partes[3])
        estado_pagina = user_data.get(f'medidas:{id_transaccion}', {})
        if _estado_caducado(estado_pagina):
            user_data.pop(f'medidas:{id_transaccion}', None)
            await query.answer(
                'Esta lista caducó. Procesa de nuevo el ticket.',
                show_alert=True,
            )
            return
        await query.answer()
        await _mostrar_pagina_medidas(
            query, id_transaccion, pagina, user_data,
        )
        return
    if len(partes) >= 4 and partes[1] == 'unit':
        id_transaccion = int(partes[2])
        id_linea = int(partes[3])
        estado = user_data.get('medida_actual', {})
        if (_estado_caducado(estado)
                or estado.get('id_linea') != id_linea
                or estado.get('id_transaccion') != id_transaccion
                or estado.get('stage') != 'await_unit'):
            user_data.pop('medida_actual', None)
            await query.answer('Estado caducado. Solicita la medida de nuevo.',
                               show_alert=True)
            return
        unidad = partes[4] if len(partes) == 5 else ''
        if unidad not in ('kg', 'l', 'ud'):
            await query.answer('Unidad no válida.', show_alert=True)
            return
        await query.answer()
        aplicada = await asyncio.to_thread(
            aplicar_medida_linea,
            id_linea,
            float(estado['cantidad']),
            unidad,
        )
        user_data.pop('medida_actual', None)
        await _mostrar_pagina_medidas(
            query,
            id_transaccion,
            int(estado.get('pagina', 0)),
            user_data,
            nota=(
                'Medida guardada.'
                if aplicada else 'No se pudo aplicar esa unidad a la línea.'
            ),
        )
        return
    if len(partes) != 4:
        await query.answer('Acción de medida no válida.', show_alert=True)
        return
    accion, id_transaccion, id_linea = (
        partes[1], int(partes[2]), int(partes[3]),
    )
    estado_pagina = user_data.get(f'medidas:{id_transaccion}', {})
    if _estado_caducado(estado_pagina):
        user_data.pop(f'medidas:{id_transaccion}', None)
        await query.answer('Esta lista caducó.', show_alert=True)
        return
    lineas = await asyncio.to_thread(
        _lineas_a_preguntar_por_medida,
        id_transaccion,
        estado_pagina.get('omitidas', []),
    )
    linea = next(
        (fila for fila in lineas if int(fila['id_linea']) == id_linea),
        None,
    )
    if linea is None:
        await query.answer('La línea ya no está pendiente.', show_alert=True)
        return
    if accion == 'new':
        estado = {
            'id_transaccion': id_transaccion,
            'id_linea': id_linea,
            'pagina': int(estado_pagina.get('pagina', 0)),
            'stage': 'await_quantity',
            'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
            'chat_id': query.message.chat_id,
            'message_id': query.message.message_id,
        }
        user_data['medida_actual'] = estado
        await query.answer()
        await _editar_mensaje_seguro(
            query, 'Escribe el peso o cantidad de la línea:',
        )
        return
    if accion == 'prev':
        ultima = linea.get('ultima_medida')
        if ultima is None:
            await query.answer('No hay una medida anterior.', show_alert=True)
            return
        aplicada = await asyncio.to_thread(
            aplicar_medida_linea,
            id_linea,
            float(ultima['cantidad_medida']),
            str(ultima['unidad_base']),
        )
        await query.answer()
        await _mostrar_pagina_medidas(
            query,
            id_transaccion,
            int(estado_pagina.get('pagina', 0)),
            user_data,
            nota=(
                'Medida anterior guardada.'
                if aplicada else 'No se pudo aplicar la medida anterior.'
            ),
        )
        return
    if accion == 'none':
        omitidas = list(estado_pagina.get('omitidas', []))
        omitidas.append(id_linea)
        estado_pagina['omitidas'] = omitidas
        await query.answer()
        await _mostrar_pagina_medidas(
            query,
            id_transaccion,
            int(estado_pagina.get('pagina', 0)),
            user_data,
            nota='Se deja la línea sin peso.',
        )
        return
    await query.answer('Acción no disponible.', show_alert=True)


async def _manejar_callback_sin_medida(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        partes: list[str]) -> None:
    user_data = _obtener_user_data(context)
    if len(partes) == 3 and partes[1] == 'list':
        await query.answer()
        await _mostrar_lista_sin_medida(query, context, int(partes[2]))
        return
    if len(partes) < 3:
        await query.answer('Acción de medida no válida.', show_alert=True)
        return
    accion, id_linea = partes[1], int(partes[2])
    pagina_estado = user_data.get('sin_medida_lista', {})
    if pagina_estado and _estado_caducado(pagina_estado):
        user_data.pop('sin_medida_lista', None)
        pagina = 0
    else:
        pagina = int(pagina_estado.get('pagina', 0))
    if accion == 'line':
        await query.answer()
        await _mostrar_tarjeta_sin_medida(query, id_linea, pagina)
        return
    if accion == 'new':
        fila = await asyncio.to_thread(obtener_linea_sin_medida, id_linea)
        if fila is None:
            await query.answer('La línea ya no está pendiente.', show_alert=True)
            return
        user_data['medida_actual'] = {
            'id_linea': id_linea,
            'pagina': pagina,
            'stage': 'await_quantity',
            'origen': 'sin_medida',
            'chat_id': query.message.chat_id,
            'message_id': query.message.message_id,
            'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
        }
        await query.answer()
        await _editar_mensaje_seguro(
            query, 'Escribe el peso o cantidad de la línea:',
        )
        return
    if accion == 'unit':
        estado = user_data.get('medida_actual', {})
        if (_estado_caducado(estado)
                or estado.get('origen') != 'sin_medida'
                or estado.get('stage') != 'await_unit'
                or int(estado.get('id_linea', -1)) != id_linea):
            user_data.pop('medida_actual', None)
            await query.answer('La entrada de medida caducó.', show_alert=True)
            return
        unidad = partes[3] if len(partes) == 4 else ''
        if unidad not in ('kg', 'l', 'ud'):
            await query.answer('Unidad no válida.', show_alert=True)
            return
        aplicada = await asyncio.to_thread(
            aplicar_medida_linea, id_linea,
            float(estado['cantidad']), unidad,
        )
        user_data.pop('medida_actual', None)
        await query.answer()
        if aplicada:
            await _mostrar_lista_sin_medida(
                query, context, int(estado.get('pagina', pagina)),
            )
        else:
            await _mostrar_tarjeta_sin_medida(
                query, id_linea, int(estado.get('pagina', pagina)),
                'La unidad no coincide con la unidad base del producto.',
            )
        return
    fila = await asyncio.to_thread(obtener_linea_sin_medida, id_linea)
    if fila is None:
        await query.answer('La línea ya no está pendiente.', show_alert=True)
        await _mostrar_lista_sin_medida(query, context, pagina)
        return
    if accion == 'prev':
        id_alias = fila.get('id_alias')
        ultima = (
            await asyncio.to_thread(ultima_medida_alias, int(id_alias))
            if id_alias is not None else None
        )
        if ultima is None:
            await query.answer('No hay una medida anterior.', show_alert=True)
            await _mostrar_tarjeta_sin_medida(query, id_linea, pagina)
            return
        aplicada = await asyncio.to_thread(
            aplicar_medida_linea, id_linea,
            float(ultima['cantidad_medida']), str(ultima['unidad_base']),
        )
        await query.answer()
        if aplicada:
            await _mostrar_lista_sin_medida(query, context, pagina)
        else:
            await _mostrar_tarjeta_sin_medida(
                query, id_linea, pagina,
                'La medida anterior usa una unidad distinta de la base.',
            )
        return
    if accion == 'skip':
        await asyncio.to_thread(descartar_medida_linea, id_linea)
        await query.answer()
        await _mostrar_lista_sin_medida(query, context, pagina)
        return
    await query.answer('Acción no disponible.', show_alert=True)


async def _mostrar_borrador_compra(
        context: ContextTypes.DEFAULT_TYPE,
        estado: dict[str, Any],
        mensaje_nuevo: bool = False) -> None:
    borrador = estado['borrador']
    if not mensaje_nuevo:
        await _editar_mensaje_seguro(
            context.bot,
            formatear_borrador(borrador),
            InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        '✅ Guardar',
                        callback_data=f"buy:{estado['token']}:save",
                    ),
                    InlineKeyboardButton(
                        '✏️ Editar',
                        callback_data=f"buy:{estado['token']}:edit",
                    ),
                    InlineKeyboardButton(
                        '✖ Cancelar',
                        callback_data=f"buy:{estado['token']}:cancel",
                    ),
                ],
            ]),
            chat_id=estado['chat_id'],
            message_id=estado['message_id'],
        )
        _renovar_estado(estado)
        return
    mensaje = await context.bot.send_message(
        chat_id=estado['chat_id'],
        text=formatear_borrador(borrador),
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton(
                '✅ Guardar', callback_data=f"buy:{estado['token']}:save",
            ),
            InlineKeyboardButton(
                '✏️ Editar', callback_data=f"buy:{estado['token']}:edit",
            ),
            InlineKeyboardButton(
                '✖ Cancelar', callback_data=f"buy:{estado['token']}:cancel",
            ),
        ]]),
    )
    estado['message_id'] = mensaje.message_id
    _renovar_estado(estado)


def _teclado_editar_compra(token: str) -> InlineKeyboardMarkup:
    campos = (
        ('producto', 'producto'),
        ('establecimiento', 'establecimiento'),
        ('importe', 'importe_total'),
        ('cantidad', 'cantidad'),
        ('fecha', 'fecha'),
    )
    botones = [
        [InlineKeyboardButton(
            etiqueta, callback_data=f'buy:{token}:field:{campo}',
        )]
        for etiqueta, campo in campos
    ]
    botones.append([InlineKeyboardButton(
        '‹ Vista previa', callback_data=f'buy:{token}:preview',
    )])
    return InlineKeyboardMarkup(botones)


async def _mostrar_detalle_alias(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        estado: dict[str, Any]) -> None:
    await _mostrar_detalle_pendiente(
        query, context, 'alias', int(estado['id_item']), int(estado['pagina']),
    )


## -- ## -- ## -- ## --| FUNCIONES|-- ## -- ## -- ## -- ##
#----| Iniciar bot
async def cmd_start(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Envía un saludo y la lista de comandos disponibles."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    await update.message.reply_text(TEXTO_AYUDA)


#----| Mostrar ayuda
async def cmd_ayuda(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra la lista de comandos disponibles."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    await update.message.reply_text(TEXTO_AYUDA)


async def cmd_compra(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Interpreta una compra y muestra su borrador sin guardarlo."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    texto = ' '.join(context.args or []).strip()
    if not texto:
        await update.message.reply_text('Uso: /compra <texto>')
        return
    try:
        borrador = await asyncio.to_thread(
            interpretar_compra, texto, date.today(),
        )
        resuelto = await asyncio.to_thread(resolver_borrador, borrador)
        estado: dict[str, Any] = {
            'borrador': resuelto or borrador,
            'token': str(time.time_ns()),
            'chat_id': update.message.chat_id,
            'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
            'stage': 'preview',
        }
        _obtener_user_data(context)['compra_manual'] = estado
        await _mostrar_borrador_compra(context, estado, True)
    except Exception:
        logger.exception('[BOT] Error al preparar compra manual')
        await update.message.reply_text(
            'No se pudo interpretar la compra. Inténtalo de nuevo.'
        )


async def cmd_precio(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Responde una consulta de precios."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    texto = ' '.join(context.args or []).strip()
    if not texto:
        await update.message.reply_text('Uso: /precio <texto>')
        return
    try:
        respuesta = await _consultar_precio(texto)
        await update.message.reply_text(respuesta)
    except Exception:
        logger.exception('[BOT] Error al responder consulta de precio')
        await update.message.reply_text('No se pudo consultar el precio.')


async def _consultar_precio(texto: str) -> str:
    """Obtiene la respuesta que comparten /precio y el menú."""
    return await asyncio.to_thread(responder_consulta, texto)


async def _datos_gasto_mensual(meses: int) -> list[dict[str, Any]]:
    return await asyncio.to_thread(gasto_por_mes, meses)


async def _datos_gastos_categoria(meses: Optional[int] = None) -> tuple[list[dict[str, Any]], str, str]:
    hoy = date.today()
    desde = hoy.replace(day=1) if meses is None else _fecha_hace_meses(hoy, meses)
    hasta_consulta = hoy + timedelta(days=1)
    filas = await asyncio.to_thread(
        gasto_por_categoria, desde.isoformat(), hasta_consulta.isoformat(),
    )
    return filas, desde.isoformat(), hoy.isoformat()


async def _datos_gastos_establecimiento(
        meses: Optional[int] = None) -> tuple[list[dict[str, Any]], str, str]:
    hoy = date.today()
    desde = hoy.replace(day=1) if meses is None else _fecha_hace_meses(hoy, meses)
    hasta_consulta = hoy + timedelta(days=1)
    filas = await asyncio.to_thread(
        gasto_por_establecimiento,
        desde.isoformat(), hasta_consulta.isoformat(),
    )
    return filas, desde.isoformat(), hoy.isoformat()


def _fecha_hace_meses(hoy: date, meses: int) -> date:
    """Resta meses de calendario y limita el día al último del mes destino."""
    indice = hoy.year * 12 + hoy.month - 1 - meses
    anio, mes0 = divmod(indice, 12)
    mes = mes0 + 1
    ultimo = (date(anio + (mes == 12), 1 if mes == 12 else mes + 1, 1) - timedelta(days=1)).day
    return date(anio, mes, min(hoy.day, ultimo))


async def _clasificar_y_resumir() -> str:
    resultado = await asyncio.to_thread(clasificar_pendientes)
    return resumen_clasificacion(resultado)


async def _clasificar_tras_ticket(bot: Any, chat_id: int) -> None:
    """Clasifica pendientes tras guardar un ticket sin bloquear otros intentos."""
    if _lock_clasificar.locked():
        return
    try:
        async with _lock_clasificar:
            resultado = await asyncio.to_thread(clasificar_pendientes)
        if resultado.get('grupos_procesados', 0) > 0 or resultado.get('lineas_asignadas', 0) > 0:
            await bot.send_message(chat_id=chat_id, text=resumen_clasificacion(resultado))
    except Exception:
        logger.exception('[BOT] Error al clasificar después de procesar ticket')


async def _texto_tickets_revisar() -> str:
    filas = await asyncio.to_thread(listar_transacciones_revisar)
    return lista_tickets_revisar(filas)


def _conteos_producto(id_producto: int) -> Optional[dict[str, int]]:
    """Cuenta líneas y alias del producto antes de una fusión."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SELECT COUNT(*) FROM kina.lineas_ticket WHERE id_producto = %s;', (id_producto,))
            fila_lineas = cursor.fetchone()
            if fila_lineas is None:
                logger.warning('[BOT] No se obtuvo el conteo de líneas del producto %s', id_producto)
                return None
            lineas = int(fila_lineas[0])
            cursor.execute('SELECT COUNT(*) FROM kina.alias_productos WHERE id_producto = %s;', (id_producto,))
            fila_alias = cursor.fetchone()
            if fila_alias is None:
                logger.warning('[BOT] No se obtuvo el conteo de alias del producto %s', id_producto)
                return None
            alias = int(fila_alias[0])
            return {'lineas': lineas, 'alias': alias}


#----| Procesar foto de ticket
async def manejar_foto(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Guarda la foto pendiente antes de descargar y procesar el ticket."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None or not update.message.photo:
        return
    mensaje = update.message
    fecha_forzada = None
    coincidencia = re.search(
        r'\bfecha\s+(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})\b',
        mensaje.caption or '',
        flags=re.IGNORECASE,
    )
    if coincidencia:
        valor_fecha = coincidencia.group(1)
        try:
            fecha_forzada = datetime.strptime(
                valor_fecha,
                '%Y-%m-%d' if '-' in valor_fecha else '%d/%m/%Y',
            ).date()
        except ValueError:
            await mensaje.reply_text(
                'La fecha indicada no es válida. Usa AAAA-MM-DD o DD/MM/AAAA.'
            )
            return
    try:
        id_pendiente = await asyncio.to_thread(
            crear_pendiente,
            mensaje.photo[-1].file_id,
            mensaje.chat_id,
            mensaje.message_id,
            fecha_forzada,
        )
    except Exception:
        logger.exception('[BOT] No se pudo guardar la foto como pendiente')
        await mensaje.reply_text(
            'No se pudo guardar la foto pendiente. Inténtalo de nuevo.'
        )
        return
    try:
        descargar = _crear_descargador(
            context.bot, asyncio.get_running_loop(),
        )
        resultado = await asyncio.to_thread(
            procesar_pendiente, id_pendiente, descargar,
        )
        if resultado.get('duplicado') is True:
            await asyncio.to_thread(
                marcar_procesado,
                id_pendiente,
                resultado.get('id_transaccion'),
            )
    except Exception:
        logger.exception('[BOT] Error al procesar la foto pendiente')
        await update.message.reply_text(
            'Guardado, lo reintento cuando vuelva la conexión'
        )
        return
    await mensaje.reply_text(resumen_ticket(resultado))
    if resultado.get('duplicado') is not True:
        await _clasificar_tras_ticket(context.bot, mensaje.chat_id)
        try:
            await _preguntar_medidas(
                context.bot,
                mensaje.chat_id,
                resultado.get('id_transaccion'),
                context,
            )
        except Exception:
            logger.exception(
                '[BOT] No se pudieron mostrar las líneas sin medida',
            )


async def reintentar_pendientes_job(
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Reintenta los tickets guardados y comunica el resultado a cada chat."""
    try:
        descargar = _crear_descargador(
            context.bot, asyncio.get_running_loop(),
        )
        resultados = await asyncio.to_thread(
            reintentar_pendientes, descargar,
        )
    except Exception:
        logger.exception('[BOT] Falló el job de reintento de tickets')
        return
    for item in resultados:
        try:
            pendiente = await asyncio.to_thread(
                obtener_pendiente, int(item['id_pendiente']),
            )
            if pendiente is None:
                logger.error(
                    '[BOT] No existe el pendiente %s devuelto por el reintento',
                    item['id_pendiente'],
                )
                continue
            chat_id = int(pendiente['chat_id'])
            if 'error' in item:
                intentos = int(item.get('intentos', 0))
                if intentos >= 12:
                    if int(item['id_pendiente']) not in _tickets_aviso_agotado:
                        await context.bot.send_message(chat_id=chat_id, text=(
                            f"El ticket pendiente #{item['id_pendiente']} no se pudo procesar tras 12 intentos. "
                            'Ya no se reintentará: reenvía la foto si quieres probar de nuevo.'
                        ))
                        _tickets_aviso_agotado.add(int(item['id_pendiente']))
                elif intentos == 1:
                    await context.bot.send_message(chat_id=chat_id, text=(
                        'No se pudo procesar el ticket pendiente. Se volverá a intentar'
                    ))
                continue
            resultado = item['resultado']
            if resultado.get('duplicado') is True:
                await asyncio.to_thread(
                    marcar_procesado,
                    int(item['id_pendiente']),
                    resultado.get('id_transaccion'),
                )
            await context.bot.send_message(
                chat_id=chat_id,
                text=resumen_ticket(resultado),
            )
            if resultado.get('duplicado') is not True:
                await _clasificar_tras_ticket(context.bot, chat_id)
                await _preguntar_medidas(
                    context.bot,
                    chat_id,
                    resultado.get('id_transaccion'),
                    context,
                )
        except Exception:
            logger.exception(
                '[BOT] No se pudo notificar el resultado del pendiente %s',
                item.get('id_pendiente'),
            )


#----| Cancelar acción en curso
async def cmd_cancelar(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Limpia el estado de revisión pendiente, compra manual, medida y formato."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    user_data = _obtener_user_data(context)
    user_data.pop('pendientes_revision', None)
    user_data.pop('compra_manual', None)
    user_data.pop('medida_actual', None)
    await update.message.reply_text('Cancelado')


#----| Clasificar pendientes
async def cmd_clasificar(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Clasifica las líneas de ticket pendientes."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    try:
        await update.message.reply_text(await _clasificar_y_resumir())
    except Exception:
        logger.exception('[BOT] Error al clasificar pendientes')
        await update.message.reply_text('No se pudieron clasificar los pendientes.')


#----| Listar tickets por revisar
async def cmd_revisar(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra los tickets marcados para revisión manual."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    try:
        await _responder_en_trozos(update, await _texto_tickets_revisar())
    except Exception:
        logger.exception('[BOT] Error al listar tickets por revisar')
        await update.message.reply_text('No se pudieron consultar los tickets.')


#----| Listar pendientes de verificación
async def _obtener_pendientes_pagina(
        pagina: int, tipo: str = 'alias') -> tuple[list[dict[str, Any]], int, bool]:
    """Obtiene una página de una sola lista de pendientes."""
    if tipo not in ('alias', 'producto'):
        raise ValueError(f'Tipo de pendiente no válido: {tipo}')
    pagina_actual: int = max(0, pagina)
    while True:
        listar = (listar_alias_pendientes if tipo == 'alias'
                  else listar_productos_pendientes)
        filas = await asyncio.to_thread(listar, (pagina_actual * 10) + 11)
        for fila in filas:
            fila['tipo'] = tipo
        if tipo == 'alias':
            for fila in filas:
                detalle = await asyncio.to_thread(
                    obtener_detalle_pendiente, 'alias', int(fila['id_alias']),
                )
                if detalle is not None:
                    fila['unidad_base'] = detalle.get('unidad_base')
        inicio = pagina_actual * 10
        hay_siguiente: bool = len(filas) > inicio + 10
        filas_pagina: list[dict[str, Any]] = filas[inicio:inicio + 10]
        if filas_pagina or pagina_actual == 0:
            return filas_pagina, pagina_actual, hay_siguiente
        pagina_actual -= 1


def _teclado_pendientes(
        filas: list[dict[str, Any]],
        pagina: int,
        hay_siguiente: bool = False,
        tipo: str = 'alias') -> InlineKeyboardMarkup:
    """Construye el teclado numerado y los controles de paginación."""
    botones: list[list[InlineKeyboardButton]] = []
    for inicio in range(0, len(filas), 5):
        botones.append([
            InlineKeyboardButton(
                str(indice + 1),
                callback_data=f'v:{tipo}:{pagina}:{indice + 1}',
            )
            for indice in range(inicio, min(inicio + 5, len(filas)))
        ])
    botones.append([
        InlineKeyboardButton(
            '✅ Todos correctos', callback_data=f'ok:{tipo}:{pagina}',
        ),
    ])
    fila_paginacion: list[InlineKeyboardButton] = []
    if pagina > 0:
        fila_paginacion.append(
            InlineKeyboardButton('‹ Anterior', callback_data=f'p:{tipo}:{pagina - 1}'),
        )
    if hay_siguiente:
        fila_paginacion.append(
            InlineKeyboardButton('Siguiente ›', callback_data=f'p:{tipo}:{pagina + 1}'),
        )
    if fila_paginacion:
        botones.append(fila_paginacion)
    botones.append([InlineKeyboardButton('‹ Menú', callback_data='m:home')])
    return InlineKeyboardMarkup(botones)


async def _mostrar_lista_pendientes(
        query: Any, pagina: int, tipo: str = 'alias') -> None:
    """Edita el mensaje actual con la página solicitada."""
    filas, pagina_actual, hay_siguiente = await _obtener_pendientes_pagina(
        pagina, tipo,
    )
    if not filas:
        await _editar_mensaje_seguro(query, 'No hay pendientes 🎉', InlineKeyboardMarkup([[InlineKeyboardButton('‹ Menú', callback_data='m:home')]]))
        return
    texto = lista_pendientes_con_ids(filas, pagina_actual)[0]
    await _editar_mensaje_seguro(
        query,
        texto,
        _teclado_pendientes(filas, pagina_actual, hay_siguiente, tipo),
    )


async def _obtener_pagina_sin_medida(
        pagina: int) -> tuple[list[dict[str, Any]], int, bool]:
    pagina = max(0, pagina)
    while True:
        filas = await asyncio.to_thread(
            listar_lineas_sin_medida_todas, pagina * 5, 6,
        )
        pagina_filas = filas[:5]
        if pagina_filas or pagina == 0:
            return pagina_filas, pagina, len(filas) > 5
        pagina -= 1


async def _mostrar_lista_sin_medida(
        query: Any, context: ContextTypes.DEFAULT_TYPE, pagina: int = 0) -> None:
    filas, pagina_actual, hay_siguiente = await _obtener_pagina_sin_medida(pagina)
    if not filas:
        await _editar_mensaje_seguro(query, 'No hay líneas pendientes de medida.', InlineKeyboardMarkup([[InlineKeyboardButton('‹ Menú', callback_data='m:home')]]))
        return
    botones = [[InlineKeyboardButton(
        f"{fila.get('nombre_original_ticket') or 'Línea'} · "
        f"{fila.get('nombre_producto') or 'Sin producto'}",
        callback_data=f"sm:line:{fila['id_linea']}",
    )] for fila in filas]
    nav = []
    if pagina_actual > 0:
        nav.append(InlineKeyboardButton(
            '‹ Anterior', callback_data=f'sm:list:{pagina_actual - 1}',
        ))
    if hay_siguiente:
        nav.append(InlineKeyboardButton(
            'Siguiente ›', callback_data=f'sm:list:{pagina_actual + 1}',
        ))
    if nav:
        botones.append(nav)
    botones.append([InlineKeyboardButton('‹ Menú', callback_data='m:home')])
    await _editar_mensaje_seguro(
        query, formatear_lista_lineas_sin_medida(filas, pagina_actual),
        InlineKeyboardMarkup(botones),
    )
    _obtener_user_data(context)['sin_medida_lista'] = {
        'pagina': pagina_actual,
        'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
    }


async def _mostrar_tarjeta_sin_medida(
        query: Any, id_linea: int, pagina: int, nota: Optional[str] = None) -> None:
    fila = await asyncio.to_thread(obtener_linea_sin_medida, id_linea)
    if fila is None:
        await _editar_mensaje_seguro(query, 'La línea ya no está pendiente de medida.')
        return
    texto = texto_tarjeta_sin_medida(fila)
    if nota:
        texto = f'{nota}\n\n{texto}'
    botones = [[InlineKeyboardButton(
        '✏️ Escribir medida', callback_data=f"sm:new:{id_linea}",
    )]]
    id_alias = fila.get('id_alias')
    ultima = (
        await asyncio.to_thread(ultima_medida_alias, int(id_alias))
        if id_alias is not None else None
    )
    if ultima:
        cantidad = _formatear_cantidad(ultima['cantidad_medida'])
        unidad = str(ultima['unidad_base'])
        botones.append([InlineKeyboardButton(
            f'Usar anterior ({cantidad} {unidad})',
            callback_data=f'sm:prev:{id_linea}',
        )])
    botones.extend([
        [InlineKeyboardButton(
            '🗑 Descartar', callback_data=f'sm:skip:{id_linea}',
        )],
        [InlineKeyboardButton(
            '‹ Volver', callback_data=f'sm:list:{pagina}',
        )],
        [InlineKeyboardButton('‹ Menú', callback_data='m:home')],
    ])
    await _editar_mensaje_seguro(
        query, texto, InlineKeyboardMarkup(botones),
    )


async def abrir_pendientes(destino: Any, tipo: str, pagina: int = 0) -> None:
    """Abre una lista en un mensaje nuevo o edita el mensaje de un callback."""
    filas, pagina_actual, hay_siguiente = await _obtener_pendientes_pagina(
        pagina, tipo,
    )
    texto = lista_pendientes_con_ids(filas, pagina_actual)[0]
    teclado = (_teclado_pendientes(filas, pagina_actual, hay_siguiente, tipo)
               if filas else InlineKeyboardMarkup([[InlineKeyboardButton('‹ Menú', callback_data='m:home')]]))
    if hasattr(destino, 'edit_message_text'):
        await _editar_mensaje_seguro(destino, texto, teclado)
    else:
        await destino.reply_text(texto, reply_markup=teclado)


def _texto_detalle_pendiente(
        detalle: dict[str, Any],
        formato: Optional[dict[str, Any]] = None) -> str:
    """Formatea el producto y los datos actuales para su revisión."""
    nombre_producto: str = str(detalle.get('nombre_estandar') or 'Sin producto')
    categoria: str = str(detalle.get('nombre_categoria') or 'Sin categoría')
    unidad: str = str(detalle.get('unidad_base') or 'Sin unidad')
    if detalle.get('alias'):
        modo = formato.get('formato_modo') if formato else None
        if formato is not None and modo == 'fijo':
            formato_texto = (
                f"Fijo - {_formatear_cantidad(formato.get('formato_cantidad'))} "
                f"{formato.get('formato_unidad')} por unidad"
            )
        elif modo == 'variable':
            formato_texto = 'Variable (se pregunta en cada ticket)'
        elif unidad in ('kg', 'l'):
            formato_texto = 'Falta (Sin él no se calcula el €/kg o €/l)'
        else:
            formato_texto = 'Sin formato'
        return (
            f"🏷️ Alias: {detalle['alias']}\n"
            f'🍎 Producto: {nombre_producto}\n'
            f'📦 Categoría: {categoria}\n'
            f'📏 Unidad base: {unidad}\n'
            f'🧃 Formato Envase: {formato_texto}'
        )
    return (
        f'🏷️ Producto: {nombre_producto}\n'
        f'📦 Categoría: {categoria} · Unidad base: {unidad}'
    )


def _formatear_cantidad(valor: Any) -> str:
    """Formatea una cantidad visible con coma decimal y sin ceros finales."""
    cantidad: str = format(Decimal(str(valor)).normalize(), 'f')
    if '.' in cantidad:
        cantidad = cantidad.rstrip('0').rstrip('.')
    return cantidad.replace('.', ',')


def _teclado_detalle(
        tipo: str = 'producto',
        id_item: Optional[int] = None,
        verificado: bool = False) -> InlineKeyboardMarkup:
    """Construye las acciones de un pendiente."""
    accion = ('✏️ Renombrar' if tipo == 'producto'
              else '🍎 Cambiar producto')
    callback = 'd:rename_product' if tipo == 'producto' else 'd:product'
    primera_fila = [InlineKeyboardButton('‹ Volver', callback_data='d:list')]
    if tipo != 'producto' or not verificado:
        primera_fila.insert(
            0, InlineKeyboardButton('✅ Correcto', callback_data='d:ok'),
        )
    filas = [
        primera_fila,
        [InlineKeyboardButton(accion, callback_data=callback)],
        [
            InlineKeyboardButton('Categoría', callback_data='d:category'),
            InlineKeyboardButton('Unidad', callback_data='d:unit'),
        ],
    ]
    if tipo == 'alias':
        filas.insert(2, [InlineKeyboardButton(
            '✏️ Renombrar producto', callback_data='d:rename_product',
        )])
    if tipo == 'alias' and id_item is not None:
        filas.append([InlineKeyboardButton(
            '📏 Formato', callback_data=f'fmt:open:{id_item}',
        )])
    if tipo == 'producto':
        filas.append([InlineKeyboardButton('🔀 Fusionar en otro…', callback_data='d:merge')])
    filas.append([InlineKeyboardButton('‹ Menú', callback_data='m:home')])
    return InlineKeyboardMarkup(filas)


def _producto_verificado(id_producto: int) -> bool:
    """Consulta si un producto está marcado como verificado."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(
                'SELECT verificado FROM kina.productos WHERE id_producto = %s;',
                (id_producto,),
            )
            fila = cursor.fetchone()
            return bool(fila and fila[0])


async def _mostrar_detalle_pendiente(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        tipo: str,
        id_item: int,
        pagina: int) -> None:
    """Carga el detalle actualizado y lo muestra en el mismo mensaje."""
    if query.message is None:
        return
    detalle = await asyncio.to_thread(
        obtener_detalle_pendiente, tipo, id_item,
    )
    if detalle is None:
        raise LookupError(f'No se encontró {tipo} {id_item}')
    verificado = (
        await asyncio.to_thread(
            _producto_verificado, int(detalle['id_producto']),
        )
        if tipo == 'producto' else False
    )
    formato = (
        await asyncio.to_thread(obtener_formato_alias, id_item)
        if tipo == 'alias' else None
    )
    user_data = _obtener_user_data(context)
    user_data['pendientes_revision'] = {
        'stage': 'detail',
        'tipo': tipo,
        'id_item': id_item,
        'id_producto': detalle['id_producto'],
        'pagina': pagina,
        'chat_id': query.message.chat_id,
        'message_id': query.message.message_id,
        'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
    }
    await _editar_mensaje_seguro(
        query,
        _texto_detalle_pendiente(detalle, formato),
        _teclado_detalle(tipo, id_item, verificado),
    )


async def _editar_mensaje_revision(
        context: ContextTypes.DEFAULT_TYPE,
        estado: dict[str, Any],
        texto: str,
        teclado: Optional[InlineKeyboardMarkup] = None) -> None:
    """Edita el mensaje que inició el flujo de revisión."""
    await _editar_mensaje_seguro(
        context.bot,
        texto,
        teclado,
        chat_id=estado['chat_id'],
        message_id=estado['message_id'],
    )


async def _marcar_fila_verificada(fila: dict[str, Any]) -> None:
    """Marca la fila y, para alias, también el producto asociado."""
    tipo: str = str(fila['tipo'])
    id_item: int = int(fila['id_alias'] if tipo == 'alias'
                        else fila['id_producto'])
    detalle = None
    if tipo == 'alias':
        detalle = await asyncio.to_thread(
            obtener_detalle_pendiente, tipo, id_item,
        )
        if detalle is None:
            raise LookupError(f'No se encontró alias {id_item}')
    marcado: bool = await asyncio.to_thread(
        marcar_verificado, tipo, id_item,
    )
    if not marcado and tipo != 'producto':
        raise LookupError(f'No se pudo verificar {tipo} {id_item}')
    if detalle is not None:
        await asyncio.to_thread(
            marcar_verificado, 'producto', int(detalle['id_producto']),
        )
        await asyncio.to_thread(recalcular_lineas_alias, id_item)


async def cmd_pendientes(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra los pendientes de verificación con paginación inline."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    try:
        await update.message.reply_text(
            '¿Qué pendientes quieres revisar?',
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton('Alias', callback_data='pend:alias:0'),
                InlineKeyboardButton('Productos', callback_data='pend:producto:0'),
            ], [InlineKeyboardButton(
                'Sin medida', callback_data='sm:list:0',
            )]]),
        )
    except Exception:
        logger.exception('[BOT] Error al listar pendientes de verificación')
        await update.message.reply_text(
            'No se pudieron consultar los pendientes de verificación.'
        )


#----| Gestionar callbacks de pendientes
async def manejar_callback_pendientes(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Gestiona la navegación y revisión inline de pendientes."""
    query = update.callback_query
    if query is None:
        return
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        await query.answer()
        return

    user_data = _obtener_user_data(context)
    dato: str = query.data or ''
    if dato.startswith('sm:'):
        try:
            await _manejar_callback_sin_medida(
                query, context, dato.split(':'),
            )
        except Exception:
            logger.exception('[BOT] Error al gestionar una línea sin medida')
            await _editar_mensaje_seguro(
                query, 'No se pudo completar la acción de medida.',
            )
        return
    if dato.startswith(('buy:', 'fmt:', 'med:')):
        try:
            if dato.startswith('buy:'):
                await _manejar_callback_compra(
                    query, context, dato.split(':'),
                )
            elif dato.startswith('fmt:'):
                await _manejar_callback_formato(
                    query, context, dato.split(':'),
                )
            else:
                await _manejar_callback_medida(
                    query, context, dato.split(':'),
                )
        except Exception:
            logger.exception('[BOT] Error al gestionar una acción interactiva')
            try:
                await _editar_mensaje_seguro(
                    query,
                    'No se pudo completar la acción. Inténtalo de nuevo.',
                )
            except Exception:
                logger.exception(
                    '[BOT] No se pudo mostrar el error de la acción',
                )
        return
    if dato.startswith(('d:', 'cat:', 'unit:', 'prod:')):
        estado_actual: dict[str, Any] = user_data.get(
            'pendientes_revision', {},
        )
        if _estado_caducado(estado_actual):
            user_data.pop('pendientes_revision', None)
            await query.answer(
                'Estado caducado, vuelve a abrir /pendientes.',
                show_alert=True,
            )
            return
    await query.answer()

    try:
        if dato.startswith('pend:'):
            _, tipo_lista, pagina_txt = dato.split(':')
            await abrir_pendientes(query, tipo_lista, int(pagina_txt))
            return
        if dato.startswith('p:'):
            partes = dato.split(':')
            if len(partes) == 3:
                _, tipo_lista, pagina_txt = partes
            else:
                _, pagina_txt = partes
                tipo_lista = 'alias'
            await _mostrar_lista_pendientes(
                query, int(pagina_txt), tipo_lista,
            )
            return
        if dato.startswith('v:'):
            partes = dato.split(':')
            if len(partes) == 4:
                _, tipo_lista, pagina_txt, numero_txt = partes
            else:
                _, pagina_txt, numero_txt = partes
                tipo_lista = 'alias'
            pagina: int = int(pagina_txt)
            filas, pagina_actual, _ = await _obtener_pendientes_pagina(
                pagina, tipo_lista,
            )
            numero: int = int(numero_txt)
            if numero < 1 or numero > len(filas):
                await _mostrar_lista_pendientes(query, pagina_actual, tipo_lista)
                return
            fila: dict[str, Any] = filas[numero - 1]
            tipo: str = str(fila['tipo'])
            id_item: int = int(
                fila['id_alias'] if tipo == 'alias' else fila['id_producto']
            )
            await _mostrar_detalle_pendiente(
                query, context, tipo, id_item, pagina_actual,
            )
            return
        if dato.startswith('ok:'):
            partes = dato.split(':')
            if len(partes) == 3:
                _, tipo_lista, pagina_txt = partes
            else:
                _, pagina_txt = partes
                tipo_lista = 'alias'
            pagina = int(pagina_txt)
            filas, pagina_actual, _ = await _obtener_pendientes_pagina(
                pagina, tipo_lista,
            )
            for fila in filas:
                await _marcar_fila_verificada(fila)
            user_data.pop('pendientes_revision', None)
            await _mostrar_lista_pendientes(query, pagina_actual, tipo_lista)
            return

        estado: dict[str, Any] = user_data.get(
            'pendientes_revision', {},
        )
        if dato == 'd:list':
            await _mostrar_lista_pendientes(
                query, int(estado['pagina']), str(estado['tipo']),
            )
            return
        if dato == 'd:back':
            estado['stage'] = 'detail'
            await _mostrar_detalle_pendiente(
                query, context, estado['tipo'], estado['id_item'],
                estado['pagina'],
            )
            return
        if dato == 'd:ok':
            await _marcar_fila_verificada({
                'tipo': estado['tipo'],
                'id_alias': estado['id_item'],
                'id_producto': estado['id_item'],
            })
            pagina = int(estado['pagina'])
            user_data.pop('pendientes_revision', None)
            await _mostrar_lista_pendientes(query, pagina, str(estado['tipo']))
            return
        if dato == 'd:category':
            categorias = await asyncio.to_thread(listar_categorias)
            botones = [
                [InlineKeyboardButton(
                    str(categoria['nombre']),
                    callback_data=f"cat:{categoria['id_categoria']}",
                )]
                for categoria in categorias
            ]
            botones.extend([
                [InlineKeyboardButton('➕ Nueva categoría', callback_data='cat:new')],
                [InlineKeyboardButton('✏️ Renombrar categoría', callback_data='cat:rename')],
                [InlineKeyboardButton('🔀 Fusionar categoría…', callback_data='cat:merge')],
                [InlineKeyboardButton('‹ Volver', callback_data='d:back')],
            ])
            estado['stage'] = 'category_edit'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(
                query,
                'Selecciona la categoría:',
                InlineKeyboardMarkup(botones),
            )
            return
        if dato == 'd:merge':
            detalle = await asyncio.to_thread(obtener_detalle_pendiente, 'producto', int(estado['id_item']))
            if detalle is None:
                logger.warning('[BOT] No se encontró el producto pendiente %s', estado['id_item'])
                return
            similares = await asyncio.to_thread(listar_productos_similares, str(detalle['nombre_estandar']), 8)
            botones = [[InlineKeyboardButton(str(p['nombre_estandar']), callback_data=f"mergeprod:{p['id_producto']}")]
                       for p in similares if int(p['id_producto']) != int(estado['id_item'])]
            botones.extend([[InlineKeyboardButton('Escribir otro', callback_data='mergeprod:other')],
                            [InlineKeyboardButton('‹ Volver', callback_data='d:back')]])
            estado['stage'] = 'merge_product_select'
            await _editar_mensaje_seguro(query, 'Selecciona el producto destino:', InlineKeyboardMarkup(botones))
            return
        if dato == 'cat:merge':
            categorias = await asyncio.to_thread(listar_categorias)
            botones = [[InlineKeyboardButton(str(c['nombre']), callback_data=f"catorigin:{c['id_categoria']}")]
                       for c in categorias]
            botones.append([InlineKeyboardButton('‹ Volver', callback_data='d:back')])
            estado['stage'] = 'merge_category_origin'
            await _editar_mensaje_seguro(query, 'Selecciona la categoría que quieres fusionar:', InlineKeyboardMarkup(botones))
            return
        if dato.startswith('catorigin:'):
            origen_id = int(dato.split(':')[1])
            categorias = await asyncio.to_thread(listar_categorias)
            botones = [[InlineKeyboardButton(str(c['nombre']), callback_data=f"catmerge:{origen_id}:{c['id_categoria']}")]
                       for c in categorias if int(c['id_categoria']) != origen_id]
            botones.append([InlineKeyboardButton('‹ Volver', callback_data='cat:merge')])
            estado['merge_origen'] = origen_id
            estado['stage'] = 'merge_category_select'
            await _editar_mensaje_seguro(query, 'Selecciona la categoría destino:', InlineKeyboardMarkup(botones))
            return
        if dato == 'mergeprod:other':
            estado['stage'] = 'await_merge_product_name'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(query, 'Escribe el nombre del producto destino:', InlineKeyboardMarkup([[InlineKeyboardButton('‹ Volver', callback_data='d:back')]]))
            return
        if dato.startswith('mergeprod:') and dato not in ('mergeprod:yes',):
            destino = int(dato.split(':')[1])
            conteos = await asyncio.to_thread(_conteos_producto, int(estado['id_item']))
            if conteos is None:
                return
            origen = await asyncio.to_thread(obtener_detalle_pendiente, 'producto', int(estado['id_item']))
            destino_detalle = await asyncio.to_thread(obtener_detalle_pendiente, 'producto', destino)
            if origen is None or destino_detalle is None:
                logger.warning('[BOT] No se encontró un producto para confirmar la fusión')
                return
            estado.update({'merge_destino': destino, 'stage': 'merge_product_confirm'})
            await _editar_mensaje_seguro(query,
                f"{origen['nombre_estandar']} pasará a ser {destino_detalle['nombre_estandar']} (se moverán {conteos['lineas']} líneas y {conteos['alias']} alias)",
                InlineKeyboardMarkup([[InlineKeyboardButton('✅ Sí, fusionar', callback_data='mergeprod:yes')], [InlineKeyboardButton('‹ Cancelar', callback_data='d:back')]]))
            return
        if dato == 'mergeprod:yes' and estado.get('stage') == 'merge_product_confirm':
            await asyncio.to_thread(fusionar_productos, int(estado['id_item']), int(estado['merge_destino']))
            user_data.pop('pendientes_revision', None)
            await _mostrar_lista_pendientes(query, int(estado['pagina']), 'producto')
            return
        if dato.startswith('catmerge:') and dato != 'catmerge:yes':
            _, origen_id_txt, destino_txt = dato.split(':')
            origen_id, destino = int(origen_id_txt), int(destino_txt)
            categorias = await asyncio.to_thread(listar_categorias)
            origen = next(c for c in categorias if int(c['id_categoria']) == origen_id)
            destino_cat = next(c for c in categorias if int(c['id_categoria']) == destino)
            estado.update({'merge_origen': origen_id, 'merge_destino': destino, 'stage': 'merge_category_confirm'})
            await _editar_mensaje_seguro(query, f"{origen['nombre']} pasará a ser {destino_cat['nombre']}.",
                InlineKeyboardMarkup([[InlineKeyboardButton('✅ Sí, fusionar', callback_data='catmerge:yes')], [InlineKeyboardButton('‹ Cancelar', callback_data='d:back')]]))
            return
        if dato == 'catmerge:yes' and estado.get('stage') == 'merge_category_confirm':
            await asyncio.to_thread(fusionar_categorias, int(estado['merge_origen']), int(estado['merge_destino']))
            user_data.pop('pendientes_revision', None)
            await _mostrar_lista_pendientes(query, int(estado['pagina']), 'producto')
            return
        if dato == 'd:unit':
            estado['stage'] = 'unit_edit'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(
                query,
                'Selecciona la unidad:',
                InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton('kg', callback_data='unit:kg'),
                        InlineKeyboardButton('l', callback_data='unit:l'),
                        InlineKeyboardButton('ud', callback_data='unit:ud'),
                    ],
                    [InlineKeyboardButton('‹ Volver', callback_data='d:back')],
                ]),
            )
            return
        if dato == 'd:product':
            if estado.get('tipo') != 'alias':
                await _editar_mensaje_seguro(query, 'Esta opción no está disponible.')
                return
            detalle = await asyncio.to_thread(
                obtener_detalle_pendiente,
                estado['tipo'],
                estado['id_item'],
            )
            if detalle is None:
                raise LookupError('No se encontró el alias seleccionado')
            similares = await asyncio.to_thread(
                listar_productos_similares, detalle['alias'], 5,
            )
            botones = [
                [InlineKeyboardButton(
                    str(producto['nombre_estandar']),
                    callback_data=f"prod:{producto['id_producto']}",
                )]
                for producto in similares
            ]
            botones.extend([
                [InlineKeyboardButton(
                    'Escribir otro', callback_data='prod:other',
                )],
                [InlineKeyboardButton(
                    '‹ Volver', callback_data='d:back',
                )],
            ])
            estado['stage'] = 'product_edit'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(
                query,
                'Selecciona el producto correcto:',
                InlineKeyboardMarkup(botones),
            )
            return
        if dato == 'd:rename_product':
            estado['stage'] = 'await_rename_product'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(
                query, 'Escribe el nuevo nombre del producto:',
                InlineKeyboardMarkup([[InlineKeyboardButton(
                    '‹ Volver', callback_data='d:back',
                )]]),
            )
            return
        if dato == 'cat:new':
            estado['category_creation_return_stage'] = estado.get('stage')
            estado['stage'] = 'await_new_category'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(
                query, 'Escribe el nombre de la nueva categoría:',
                InlineKeyboardMarkup([[InlineKeyboardButton(
                    '‹ Volver', callback_data='d:back',
                )]]),
            )
            return
        if dato == 'cat:rename':
            categorias = await asyncio.to_thread(listar_categorias)
            botones = [[InlineKeyboardButton(
                str(categoria['nombre']),
                callback_data=f"cat:rename:{categoria['id_categoria']}",
            )] for categoria in categorias]
            botones.append([InlineKeyboardButton(
                '‹ Volver', callback_data='d:back',
            )])
            estado['category_return_stage'] = estado.get('stage', 'category_edit')
            estado['stage'] = 'category_rename_select'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(
                query, 'Selecciona la categoría que quieres renombrar:',
                InlineKeyboardMarkup(botones),
            )
            return
        if dato.startswith('cat:'):
            partes_cat = dato.split(':')
            if len(partes_cat) == 3 and partes_cat[1] == 'rename':
                if estado.get('stage') != 'category_rename_select':
                    await _editar_mensaje_seguro(query, 'Vuelve a abrir la selección de categorías.')
                    return
                estado['id_categoria_renombrar'] = int(partes_cat[2])
                estado['stage'] = 'await_rename_category'
                _renovar_estado(estado)
                await _editar_mensaje_seguro(
                    query, 'Escribe el nuevo nombre de la categoría:',
                    InlineKeyboardMarkup([[InlineKeyboardButton(
                        '‹ Volver', callback_data='d:back',
                    )]]),
                )
                return
            if estado.get('stage') == 'category_rename_select':
                await _editar_mensaje_seguro(query, 'Elige una categoría de la lista.')
                return
            id_categoria: int = int(dato.split(':')[1])
            if estado.get('stage') == 'category_edit':
                actualizada = await asyncio.to_thread(
                    actualizar_categoria_producto,
                    int(estado['id_producto']),
                    id_categoria,
                )
                if not actualizada:
                    raise RuntimeError('No se pudo actualizar la categoría')
                estado['stage'] = 'detail'
                await _mostrar_detalle_pendiente(
                    query, context, estado['tipo'], estado['id_item'],
                    estado['pagina'],
                )
                return
            if estado.get('stage') == 'new_category':
                estado['id_categoria'] = id_categoria
                estado['stage'] = 'new_unit'
                _renovar_estado(estado)
                await _editar_mensaje_seguro(
                    query,
                    'Selecciona la unidad:',
                    InlineKeyboardMarkup([
                        [
                            InlineKeyboardButton(
                                'kg', callback_data='unit:kg',
                            ),
                            InlineKeyboardButton(
                                'l', callback_data='unit:l',
                            ),
                            InlineKeyboardButton(
                                'ud', callback_data='unit:ud',
                            ),
                        ],
                        [InlineKeyboardButton(
                            '‹ Volver', callback_data='d:back',
                        )],
                    ]),
                )
                return
        if dato.startswith('unit:'):
            unidad: str = dato.split(':')[1]
            if estado.get('stage') == 'unit_edit':
                actualizada = await asyncio.to_thread(
                    actualizar_unidad_producto,
                    int(estado['id_producto']),
                    unidad,
                )
                if not actualizada:
                    raise RuntimeError('No se pudo actualizar la unidad')
                estado['stage'] = 'detail'
                await _mostrar_detalle_pendiente(
                    query, context, estado['tipo'], estado['id_item'],
                    estado['pagina'],
                )
                return
            if estado.get('stage') == 'new_unit':
                id_producto = await asyncio.to_thread(
                    crear_producto_revision,
                    estado['nombre_producto'],
                    int(estado['id_categoria']),
                    unidad,
                )
                await asyncio.to_thread(
                    _reasignar_alias_y_recalcular,
                    int(estado['id_item']), id_producto,
                )
                await _mostrar_detalle_pendiente(
                    query, context, 'alias', int(estado['id_item']),
                    int(estado['pagina']),
                )
                return
        if dato.startswith('prod:'):
            if estado.get('stage') != 'product_edit':
                await _editar_mensaje_seguro(query, 'Esta selección ya no está activa.')
                return
            seleccion: str = dato.split(':')[1]
            if seleccion == 'other':
                estado['stage'] = 'await_merge_product_name'
                _renovar_estado(estado)
                await _editar_mensaje_seguro(
                    query,
                    'Escribe el nombre del producto destino:',
                    InlineKeyboardMarkup([[InlineKeyboardButton(
                        '‹ Volver', callback_data='d:back',
                    )]]),
                )
                return
            await asyncio.to_thread(
                _reasignar_alias_y_recalcular,
                int(estado['id_item']),
                int(seleccion),
            )
            await _mostrar_detalle_pendiente(
                query, context, 'alias', int(estado['id_item']),
                int(estado['pagina']),
            )
            return
        await _editar_mensaje_seguro(
            query, 'Esta opción ya no está disponible. Vuelve a la tarjeta.',
        )
    except Exception:
        logger.exception('[BOT] Error al gestionar pendientes inline')
        try:
            await _editar_mensaje_seguro(
                query,
                'No se pudo completar la acción. Inténtalo de nuevo más tarde.',
            )
        except Exception:
            logger.exception(
                '[BOT] No se pudo mostrar el error de la acción inline',
            )


#----| Recibir nombre de producto para reasignar alias
async def manejar_texto_producto(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Procesa el texto que solicita cualquiera de los flujos interactivos."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    user_data = _obtener_user_data(context)

    compra: dict[str, Any] = user_data.get('compra_manual', {})
    if compra:
        if _estado_caducado(compra):
            user_data.pop('compra_manual', None)
            await update.message.reply_text(
                'Estado caducado. Inicia de nuevo con /compra.'
            )
            return
        if compra.get('stage') == 'await_field':
            try:
                borrador = actualizar_campo(
                    compra['borrador'],
                    str(compra['campo']),
                    update.message.text or '',
                )
                resuelto = await asyncio.to_thread(
                    resolver_borrador, borrador,
                )
                compra['borrador'] = resuelto or borrador
                compra.pop('campo', None)
                compra['stage'] = 'preview'
                await _mostrar_borrador_compra(context, compra)
            except Exception:
                logger.exception('[BOT] No se pudo actualizar el borrador')
                await update.message.reply_text(
                    'No se pudo actualizar ese campo. Vuelve a intentarlo.'
                )
            return

    medida: dict[str, Any] = user_data.get('medida_actual', {})
    if medida:
        if _estado_caducado(medida):
            user_data.pop('medida_actual', None)
            await update.message.reply_text(
                'Estado caducado. Solicita la medida de nuevo.'
            )
            return
        if medida.get('stage') == 'await_quantity':
            try:
                cantidad = float(
                    (update.message.text or '').strip().replace(',', '.'),
                )
                if not math.isfinite(cantidad) or cantidad <= 0:
                    raise ValueError('La cantidad debe ser positiva')
            except ValueError:
                await update.message.reply_text(
                    'Escribe una cantidad válida mayor que cero.'
                )
                return
            medida['cantidad'] = cantidad
            medida['stage'] = 'await_unit'
            _renovar_estado(medida)
            id_linea = int(medida['id_linea'])
            if medida.get('origen') == 'sin_medida':
                unit_buttons = [InlineKeyboardButton(
                    unidad, callback_data=f'sm:unit:{id_linea}:{unidad}',
                ) for unidad in ('kg', 'l', 'ud')]
            else:
                id_transaccion = int(medida['id_transaccion'])
                unit_buttons = [InlineKeyboardButton(
                    unidad,
                    callback_data=f'med:unit:{id_transaccion}:{id_linea}:{unidad}',
                ) for unidad in ('kg', 'l', 'ud')]
            await _editar_mensaje_seguro(
                context.bot,
                f'Cantidad: {_formatear_cantidad(cantidad)}. '
                'Selecciona la unidad:',
                InlineKeyboardMarkup([unit_buttons]),
                chat_id=medida['chat_id'],
                message_id=medida['message_id'],
            )
            return

    estado: dict[str, Any] = user_data.get(
        'pendientes_revision', {},
    )
    if estado and _estado_caducado(estado):
        user_data.pop('pendientes_revision', None)
        await update.message.reply_text(
            'Estado caducado. Abre de nuevo /pendientes.'
        )
        return
    if estado.get('stage') == 'await_format_quantity':
        try:
            cantidad_formato = float(
                (update.message.text or '').strip().replace(',', '.'),
            )
            if not math.isfinite(cantidad_formato) or cantidad_formato <= 0:
                raise ValueError('La cantidad debe ser positiva')
        except ValueError:
            await update.message.reply_text(
                'Escribe una cantidad válida mayor que cero.'
            )
            return
        id_alias = int(estado['id_item'])
        estado['formato_cantidad'] = cantidad_formato
        estado['stage'] = 'format_unit'
        _renovar_estado(estado)
        botones_unidad = [
            InlineKeyboardButton(
                unidad, callback_data=f'fmt:unit:{id_alias}:{unidad}',
            )
            for unidad in ('kg', 'l', 'ud')
        ]
        await _editar_mensaje_revision(
            context,
            estado,
            'Selecciona la unidad del formato fijo:',
            InlineKeyboardMarkup([botones_unidad]),
        )
        return
    stage = estado.get('stage')
    texto_nombre = (update.message.text or '').strip()
    teclado_volver = InlineKeyboardMarkup([[InlineKeyboardButton(
        '‹ Volver', callback_data='d:back',
    )]])
    if stage == 'await_merge_product_name':
        destino = await asyncio.to_thread(buscar_producto_revision, normalizar_texto(texto_nombre))
        if destino is None or int(destino) == int(estado['id_item']):
            await _editar_mensaje_revision(context, estado, 'No encontré otro producto con ese nombre. Escribe otro nombre:', teclado_volver)
            return
        conteos = await asyncio.to_thread(_conteos_producto, int(estado['id_item']))
        if conteos is None:
            return
        origen = await asyncio.to_thread(obtener_detalle_pendiente, 'producto', int(estado['id_item']))
        destino_detalle = await asyncio.to_thread(obtener_detalle_pendiente, 'producto', int(destino))
        if origen is None or destino_detalle is None:
            logger.warning('[BOT] No se encontró un producto para confirmar la fusión')
            return
        estado.update({'merge_destino': int(destino), 'stage': 'merge_product_confirm'})
        await _editar_mensaje_revision(context, estado,
            f"{origen['nombre_estandar']} pasará a ser {destino_detalle['nombre_estandar']} (se moverán {conteos['lineas']} líneas y {conteos['alias']} alias)",
            InlineKeyboardMarkup([[InlineKeyboardButton('✅ Sí, fusionar', callback_data='mergeprod:yes')], [InlineKeyboardButton('‹ Cancelar', callback_data='d:back')]]))
        return
    if stage == 'await_rename_product':
        nombre = normalizar_texto(texto_nombre)
        if not nombre:
            await _editar_mensaje_revision(
                context, estado, 'Escribe un nombre de producto válido:',
                teclado_volver,
            )
            return
        try:
            resultado = await asyncio.to_thread(
                renombrar_producto, int(estado['id_producto']), nombre,
            )
            if resultado == 'duplicado':
                await _mostrar_detalle_por_mensaje(
                    context, estado,
                    'Ya existe un producto con ese nombre.',
                )
            elif resultado == 'no_existe':
                await _editar_mensaje_revision(
                    context, estado,
                    'El producto ya no existe. Abre de nuevo /pendientes.',
                    teclado_volver,
                )
            else:
                await _mostrar_detalle_por_mensaje(context, estado)
        except Exception:
            logger.exception('[BOT] Error al renombrar producto')
            await _editar_mensaje_revision(
                context, estado,
                'No se pudo renombrar el producto. Escribe otro nombre:',
                teclado_volver,
            )
        return
    if stage == 'await_new_category':
        if not texto_nombre:
            await _editar_mensaje_revision(
                context, estado, 'Escribe un nombre de categoría válido:',
                teclado_volver,
            )
            return
        try:
            id_categoria, _creada = await asyncio.to_thread(
                crear_categoria, texto_nombre,
            )
            retorno = estado.pop('category_creation_return_stage', None)
            if retorno == 'new_category':
                estado['id_categoria'] = id_categoria
                estado['stage'] = 'new_unit'
                _renovar_estado(estado)
                await _editar_mensaje_revision(
                    context, estado, 'Selecciona la unidad:',
                    InlineKeyboardMarkup([
                        [InlineKeyboardButton(
                            unidad, callback_data=f'unit:{unidad}',
                        ) for unidad in ('kg', 'l', 'ud')],
                        [InlineKeyboardButton('‹ Volver', callback_data='d:back')],
                    ]),
                )
                return
            actualizada = await asyncio.to_thread(
                actualizar_categoria_producto,
                int(estado['id_producto']), id_categoria,
            )
            if not actualizada:
                raise RuntimeError('No se pudo asignar la categoría')
            await _mostrar_detalle_por_mensaje(context, estado)
        except Exception:
            logger.exception('[BOT] Error al crear categoría')
            await _editar_mensaje_revision(
                context, estado,
                'No se pudo crear la categoría. Escribe otro nombre:',
                teclado_volver,
            )
        return
    if stage == 'await_rename_category':
        if not texto_nombre:
            await _editar_mensaje_revision(
                context, estado, 'Escribe un nombre de categoría válido:',
                teclado_volver,
            )
            return
        try:
            resultado = await asyncio.to_thread(
                renombrar_categoria,
                int(estado['id_categoria_renombrar']), texto_nombre,
            )
            if resultado == 'duplicada':
                _renovar_estado(estado)
                await _editar_mensaje_revision(
                    context, estado,
                    'Ya existe una categoría con ese nombre. Escribe otro nombre:',
                    teclado_volver,
                )
                return
            if resultado == 'no_existe':
                await _editar_mensaje_revision(
                    context, estado,
                    'La categoría ya no existe. Abre de nuevo /pendientes.',
                    teclado_volver,
                )
                return
            retorno = estado.pop('category_return_stage', 'category_edit')
            id_renombrada = int(estado.pop('id_categoria_renombrar'))
            if retorno == 'new_category':
                estado['id_categoria'] = id_renombrada
                estado['stage'] = 'new_unit'
                _renovar_estado(estado)
                await _editar_mensaje_revision(
                    context, estado, 'Categoría renombrada. Selecciona la unidad:',
                    InlineKeyboardMarkup([
                        [InlineKeyboardButton(
                            unidad, callback_data=f'unit:{unidad}',
                        ) for unidad in ('kg', 'l', 'ud')],
                        [InlineKeyboardButton('‹ Volver', callback_data='d:back')],
                    ]),
                )
            else:
                await _mostrar_detalle_por_mensaje(
                    context, estado, 'Categoría renombrada.',
                )
        except Exception:
            logger.exception('[BOT] Error al renombrar categoría')
            await _editar_mensaje_revision(
                context, estado,
                'No se pudo renombrar la categoría. Escribe otro nombre:',
                teclado_volver,
            )
        return
    if stage != 'await_product_name':
        return
    nombre_producto: str = normalizar_texto(update.message.text or '')
    if not nombre_producto:
        await _editar_mensaje_revision(
            context, estado, 'Escribe un nombre de producto válido:',
            teclado_volver,
        )
        return
    try:
        id_producto = await asyncio.to_thread(
            buscar_producto_revision, nombre_producto,
        )
        if id_producto is not None:
            await asyncio.to_thread(
                _reasignar_alias_y_recalcular,
                int(estado['id_item']), id_producto,
            )
            await _mostrar_detalle_por_mensaje(context, estado)
            return
        categorias = await asyncio.to_thread(listar_categorias)
        if not categorias:
            raise RuntimeError('No hay categorías disponibles')
        estado['nombre_producto'] = nombre_producto
        estado['stage'] = 'new_category'
        _renovar_estado(estado)
        botones = [
            [InlineKeyboardButton(
                str(categoria['nombre']),
                callback_data=f"cat:{categoria['id_categoria']}",
            )]
            for categoria in categorias
        ]
        botones.extend([
            [InlineKeyboardButton('➕ Nueva categoría', callback_data='cat:new')],
            [InlineKeyboardButton('✏️ Renombrar categoría', callback_data='cat:rename')],
            [InlineKeyboardButton('‹ Volver', callback_data='d:back')],
        ])
        await _editar_mensaje_revision(
            context,
            estado,
            'Selecciona la categoría del nuevo producto:',
            InlineKeyboardMarkup(botones),
        )
    except Exception:
        logger.exception('[BOT] Error al procesar el nuevo producto')
        await _editar_mensaje_revision(
            context, estado,
            'No se pudo procesar el producto. Escribe otro nombre:',
        )


async def _mostrar_detalle_por_mensaje(
        context: ContextTypes.DEFAULT_TYPE,
        estado: dict[str, Any], aviso: Optional[str] = None) -> None:
    """Actualiza el mensaje del flujo tras procesar un nombre escrito."""
    tipo = str(estado.get('tipo', 'alias'))
    detalle = await asyncio.to_thread(
        obtener_detalle_pendiente, tipo, int(estado['id_item']),
    )
    if detalle is None:
        raise LookupError('No se encontró el alias seleccionado')
    formato = (
        await asyncio.to_thread(obtener_formato_alias, int(estado['id_item']))
        if tipo == 'alias' else None
    )
    verificado = (
        await asyncio.to_thread(
            _producto_verificado, int(detalle['id_producto']),
        )
        if tipo == 'producto' else False
    )
    estado['tipo'] = tipo
    estado['id_producto'] = int(detalle['id_producto'])
    estado['stage'] = 'detail'
    _renovar_estado(estado)
    texto = _texto_detalle_pendiente(detalle, formato)
    if aviso:
        texto = f'{texto}\n\n{aviso}'
    await _editar_mensaje_revision(
        context,
        estado,
        texto,
        _teclado_detalle(tipo, int(estado['id_item']), verificado),
    )


#----| Marcar elemento como verificado
async def cmd_verificado(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Marca un alias o producto como verificado."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    mensaje_uso: str = 'Uso: /verificado alias 123 o /verificado producto 45'
    args = context.args or []
    if len(args) != 2 or args[0] not in ('alias', 'producto'):
        await update.message.reply_text(mensaje_uso)
        return
    try:
        id_item: int = int(args[1])
        if id_item <= 0:
            raise ValueError('El identificador debe ser positivo')
    except ValueError:
        await update.message.reply_text(mensaje_uso)
        return
    try:
        verificado: bool = await asyncio.to_thread(
            marcar_verificado, args[0], id_item,
        )
        if verificado and args[0] == 'alias':
            await asyncio.to_thread(recalcular_lineas_alias, id_item)
        if verificado:
            await update.message.reply_text(
                f'{args[0].capitalize()} {id_item} marcado como verificado.'
            )
        else:
            await update.message.reply_text(
                f'No se encontró {args[0]} {id_item}.'
            )
    except Exception:
        logger.exception('[BOT] Error al marcar elemento como verificado')
        await update.message.reply_text(
            'No se pudo marcar el elemento como verificado.'
        )


#----| Consultar gasto mensual
async def cmd_gasto(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra el gasto mensual y, si existe, su gráfico."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    args = context.args or []
    if len(args) > 1:
        await update.message.reply_text('Uso: /gasto [meses]')
        return
    try:
        meses: int = int(args[0]) if args else 6
        if meses <= 0:
            raise ValueError('El número de meses debe ser positivo')
    except ValueError:
        await update.message.reply_text('Uso: /gasto [meses]')
        return
    try:
        filas = await _datos_gasto_mensual(meses)
        await _responder_en_trozos(update, texto_gasto_mensual(filas))
    except Exception:
        logger.exception('[BOT] Error al consultar el gasto mensual')
        await update.message.reply_text('No se pudo consultar el gasto mensual.')
        return
    try:
        imagen: Any = await asyncio.to_thread(
            graficos.grafico_gasto_mensual, filas,
        )
        if imagen:
            await update.message.reply_photo(photo=imagen)
    except ModuleNotFoundError as error:
        if error.name != 'src.bot.graficos':
            logger.exception('[BOT] No se pudo cargar el gráfico mensual')
        else:
            logger.warning('[BOT] Módulo de gráficos no disponible')
    except Exception:
        logger.exception('[BOT] Error al generar o enviar el gráfico mensual')


#----| Consultar gasto por categoría
async def cmd_categorias(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra los gastos por categoría desde el inicio del mes."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    args = context.args or []
    if len(args) > 1:
        await update.message.reply_text('Uso: /categorias [meses]')
        return
    try:
        meses = int(args[0]) if args else None
        if meses is not None and meses <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text('Uso: /categorias [meses]')
        return
    try:
        filas, fecha_desde, fecha_hasta = await _datos_gastos_categoria(meses)
        texto = texto_gasto_por_categoria(filas, fecha_desde, fecha_hasta)
        if not filas:
            texto += '\nPrueba con /categorias 6 para ver los últimos 6 meses.'
        await _responder_en_trozos(
            update,
            texto
        )
    except Exception:
        logger.exception('[BOT] Error al consultar gastos por categoría')
        await update.message.reply_text(
            'No se pudieron consultar los gastos por categoría.'
        )
        return
    try:
        imagen: Any = await asyncio.to_thread(
            graficos.grafico_gasto_por_categoria,
            filas,
            fecha_desde,
            fecha_hasta,
        )
        if imagen:
            await update.message.reply_photo(photo=imagen)
    except ModuleNotFoundError as error:
        if error.name != 'src.bot.graficos':
            logger.exception('[BOT] No se pudo cargar el gráfico por categoría')
        else:
            logger.warning('[BOT] Módulo de gráficos no disponible')
    except Exception:
        logger.exception('[BOT] Error al generar o enviar el gráfico por categoría')


#----| Consultar gasto por establecimiento
async def cmd_establecimientos(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra los gastos por establecimiento desde el inicio del mes."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    args = context.args or []
    if len(args) > 1:
        await update.message.reply_text('Uso: /establecimientos [meses]')
        return
    try:
        meses = int(args[0]) if args else None
        if meses is not None and meses <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text('Uso: /establecimientos [meses]')
        return
    try:
        filas, fecha_desde, fecha_hasta = await _datos_gastos_establecimiento(meses)
        texto = texto_gasto_por_establecimiento(filas, fecha_desde, fecha_hasta)
        if not filas:
            texto += '\nPrueba con /establecimientos 6 para ver los últimos 6 meses.'
        await _responder_en_trozos(
            update,
            texto
        )
    except Exception:
        logger.exception('[BOT] Error al consultar gastos por establecimiento')
        await update.message.reply_text(
            'No se pudieron consultar los gastos por establecimiento.'
        )
        return
    try:
        imagen: Any = await asyncio.to_thread(
            graficos.grafico_gasto_por_establecimiento,
            filas,
            fecha_desde,
            fecha_hasta,
        )
        if imagen:
            await update.message.reply_photo(photo=imagen)
    except ModuleNotFoundError as error:
        if error.name != 'src.bot.graficos':
            logger.exception(
                '[BOT] No se pudo cargar el gráfico por establecimiento',
            )
        else:
            logger.warning('[BOT] Módulo de gráficos no disponible')
    except Exception:
        logger.exception(
            '[BOT] Error al generar o enviar el gráfico por establecimiento',
        )
