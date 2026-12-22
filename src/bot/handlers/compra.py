"""Comandos y flujos interactivos de compra y medidas."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
import asyncio
import time
from datetime import date
from typing import Optional, Any
#--| Terceros
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.bot.formateo import _formatear_importe, formatear_borrador
from src.database.catalogo import (
    obtener_formato_alias,
    ultima_medida_alias,
    guardar_formato_alias,
)
from src.database.transacciones import (
    descartar_medida_linea,
    aplicar_medida_linea,
    recalcular_lineas_alias,
    listar_lineas_sin_medida,
    obtener_linea_sin_medida,
)
from src.servicios.compra_manual import (
    guardar_compra,
    interpretar_compra,
    resolver_borrador,
)
from src.bot.handlers.common import (
    CADUCIDAD_ESTADO_SEGUNDOS,
    logger,
)
from src.bot.menu_handlers.shared import _teclado_principal
from src.bot.handlers.common import (
    _editar_mensaje_seguro,
    _estado_caducado,
    _limpiar_espera_nombre,
    _obtener_user_data,
    _renovar_estado,
)
from src.bot.handlers.pendientes_listas import (
    _formatear_cantidad,
    _mostrar_detalle_pendiente,
    _mostrar_lista_sin_medida,
    _mostrar_tarjeta_sin_medida,
)


#----| Listar unidades compatibles con la unidad base
def _unidades_compatibles(unidad_base: Optional[str]) -> list[str]:
    unidades = {
        'kg': ('kg', 'g'),
        'l': ('l', 'ml'),
        'ud': ('ud',),
    }
    return list(unidades.get(unidad_base or '', ()))


#----| Validar que el botón pertenece al mensaje activo
def _vista_medida_vigente(query: Any, estado: dict[str, Any]) -> bool:
    mensaje = getattr(query, 'message', None)
    if mensaje is None:
        return False
    return (
        estado.get('chat_id') is None
        or (
            estado.get('chat_id') == mensaje.chat_id
            and estado.get('message_id') == mensaje.message_id
        )
    )


#----| Formatear contexto de la medida
def _texto_contexto_medida(fila: dict[str, Any]) -> str:
    producto = fila.get('nombre_producto')
    unidad_base = fila.get('unidad_base_producto')
    texto_ticket = fila.get('nombre_original_ticket') or 'línea sin texto'
    if not fila.get('id_producto') or unidad_base not in ('kg', 'l', 'ud'):
        return (
            f'Texto del ticket: {texto_ticket}\n'
            'No hay un producto vinculado; clasifica la línea antes de '
            'registrar una medida.'
        )
    unidades = ', '.join(_unidades_compatibles(str(unidad_base)))
    return (
        f'Producto: {producto}\n'
        f'Texto del ticket: {texto_ticket}\n'
        f'Importe pagado: {_formatear_importe(fila.get("importe_linea"))} €\n'
        f'Qué medir: la cantidad comprada de este producto ({unidad_base}).\n'
        'Para qué: calcular su precio de referencia por unidad base; '
        'el importe pagado no es ese precio.\n'
        f'Unidad admitida: {unidades}.'
    )



#----| Obtener las líneas a las que se debe preguntar su medida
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


#----| Crear el teclado para seleccionar las medidas
def _teclado_medidas(
        lineas: list[dict[str, Any]],
        id_transaccion: int,
        pagina: int,
        total_paginas: int) -> InlineKeyboardMarkup:
    botones: list[list[InlineKeyboardButton]] = []
    for linea in lineas:
        id_linea = int(linea['id_linea'])
        ultima = linea.get('ultima_medida')
        if (
            ultima is not None
            and ultima.get('unidad_base') == linea.get('unidad_base_producto')
        ):
            cantidad = _formatear_cantidad(ultima['cantidad_medida'])
            unidad = str(ultima['unidad_base'])
            botones.append([InlineKeyboardButton(
                f'↩️ Usar anterior ({cantidad} {unidad})',
                callback_data=(
                    f'med:prev:{id_transaccion}:{id_linea}'
                ),
            )])
        botones.append([
            InlineKeyboardButton(
                '✏️ Escribir medida',
                callback_data=f'med:new:{id_transaccion}:{id_linea}',
            ),
            InlineKeyboardButton(
                '⏭ Dejar para luego',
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
    botones.append([InlineKeyboardButton(
        '‹ Menú', callback_data='m:home',
    )])
    return InlineKeyboardMarkup(botones)


#----| Mostrar una página de líneas que necesitan medida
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
    #Así se pagina después de filtrar omitidas para no dejar huecos en la lista.
    paginas = max(1, (len(lineas) + 4) // 5)
    pagina = max(0, min(pagina, paginas - 1))
    lineas_pagina = lineas[pagina * 5:(pagina + 1) * 5]
    if not lineas_pagina:
        texto = 'No quedan líneas pendientes de medida.'
        if nota:
            texto = f'{texto}\n\n{nota}'
        teclado = InlineKeyboardMarkup([[
            InlineKeyboardButton('‹ Menú', callback_data='m:home'),
        ]])
    else:
        texto = '\n'.join(
            f'{indice + 1 + pagina * 5}. '
            f'{linea.get("nombre_original_ticket") or "Línea"} '
            f'(pagado {_formatear_importe(linea.get("importe_linea"))} €)'
            for indice, linea in enumerate(lineas_pagina)
        )
        if nota:
            texto = f'{nota}\n\n{texto}'
        teclado = _teclado_medidas(
            lineas_pagina, id_transaccion, pagina, paginas,
        )
    if mensaje_nuevo:
        mensaje = await destino.send_message(
            chat_id=chat_id, text=texto, reply_markup=teclado,
        )
    else:
        mensaje = getattr(destino, 'message', None)
        await _editar_mensaje_seguro(destino, texto, teclado)
    chat_id_estado = (
        getattr(mensaje, 'chat_id', None)
        if mensaje is not None else estado_pagina.get('chat_id')
    )
    message_id_estado = (
        getattr(mensaje, 'message_id', None)
        if mensaje is not None else estado_pagina.get('message_id')
    )
    user_data[f'medidas:{id_transaccion}'] = {
        'pagina': pagina,
        'omitidas': estado_pagina.get('omitidas', []),
        'chat_id': chat_id_estado,
        'message_id': message_id_estado,
        'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
    }


#----| Preguntar por las medidas de una transacción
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


#----| Gestionar callbacks de compra
async def _manejar_callback_compra(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        partes: list[str]) -> None:
    user_data = _obtener_user_data(context)
    estado: dict[str, Any] = user_data.get('compra_manual', {})
    if _estado_caducado(estado):
        user_data.pop('compra_manual', None)
        await query.answer(
            'Estado caducado. Abre «Registrar compra» desde el menú.',
            show_alert=True,
        )
        return
    if len(partes) < 3 or partes[1] != estado.get('token'):
        #Así un botón de una vista previa anterior no modifica el borrador actual.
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


#----| Gestionar callbacks de formato
async def _manejar_callback_formato(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        partes: list[str]) -> None:
    user_data = _obtener_user_data(context)
    estado: dict[str, Any] = user_data.get('pendientes_revision', {})
    if _estado_caducado(estado):
        user_data.pop('pendientes_revision', None)
        await query.answer(
            'La entrada caducó. Abre Menú → Verificación → Sin medida.',
            show_alert=True,
        )
        return
    if estado.get('tipo') != 'alias':
        await query.answer('El formato solo se configura para alias.',
                           show_alert=True)
        return
    id_alias = int(estado['id_item'])
    #Así se rechaza una tarjeta vieja que apunta a otro alias.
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


#----| Gestionar callbacks de medidas
async def _manejar_callback_medida(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        partes: list[str]) -> None:
    user_data = _obtener_user_data(context)
    if len(partes) == 4 and partes[1] == 'cancel':
        id_transaccion = int(partes[2])
        id_linea = int(partes[3])
        estado = user_data.get('medida_actual', {})
        if (_estado_caducado(estado)
                or not _vista_medida_vigente(query, estado)
                or estado.get('id_linea') != id_linea
                or estado.get('id_transaccion') != id_transaccion
                or estado.get('stage') not in ('await_quantity', 'await_unit')):
            user_data.pop('medida_actual', None)
            await query.answer(
                'Entrada caducada. Puedes retomarla en '
                'Menú → Verificación → Sin medida.',
                show_alert=True,
            )
            return
        user_data.pop('medida_actual', None)
        await query.answer()
        await _mostrar_pagina_medidas(
            query,
            id_transaccion,
            int(estado.get('pagina', 0)),
            user_data,
            nota=(
                'Entrada cancelada. Puedes retomarla en '
                'Menú → Verificación → Sin medida.'
            ),
        )
        return
    if len(partes) > 2 and partes[1] == 'page':
        id_transaccion, pagina = int(partes[2]), int(partes[3])
        estado_pagina = user_data.get(f'medidas:{id_transaccion}', {})
        if _estado_caducado(estado_pagina):
            user_data.pop(f'medidas:{id_transaccion}', None)
            await query.answer(
                'Esta lista caducó. Puedes retomar la medida en '
                'Menú → Verificación → Sin medida.',
                show_alert=True,
            )
            return
        if not _vista_medida_vigente(query, estado_pagina):
            await query.answer(
                'Esta página ya no está activa.', show_alert=True,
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
                or not _vista_medida_vigente(query, estado)
                or estado.get('id_linea') != id_linea
                or estado.get('id_transaccion') != id_transaccion
                or estado.get('stage') != 'await_unit'):
            user_data.pop('medida_actual', None)
            await query.answer(
                'Entrada caducada. Puedes retomarla en '
                'Menú → Verificación → Sin medida.',
                show_alert=True,
            )
            return
        unidad = partes[4] if len(partes) == 5 else ''
        if unidad not in _unidades_compatibles(estado.get('unidad_base')):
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
    if not _vista_medida_vigente(query, estado_pagina):
        await query.answer(
            'Esta página ya no está activa.', show_alert=True,
        )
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
    pagina_actual = max(
        0,
        min(
            int(estado_pagina.get('pagina', 0)),
            max(0, (len(lineas) - 1) // 5),
        ),
    )
    lineas_visibles = lineas[pagina_actual * 5:(pagina_actual + 1) * 5]
    if linea is None or all(
        int(fila['id_linea']) != id_linea for fila in lineas_visibles
    ):
        await query.answer('La línea ya no está pendiente.', show_alert=True)
        return
    if accion == 'new':
        fila = await asyncio.to_thread(obtener_linea_sin_medida, id_linea)
        if fila is None:
            await query.answer('La línea ya no está pendiente.', show_alert=True)
            return
        if (
            not fila.get('id_producto')
            or fila.get('unidad_base_producto') not in ('kg', 'l', 'ud')
        ):
            await query.answer(
                'Primero vincula esta línea con un producto.',
                show_alert=True,
            )
            await _mostrar_pagina_medidas(
                query,
                id_transaccion,
                int(estado_pagina.get('pagina', 0)),
                user_data,
                nota=(
                    'No hay un producto vinculado; clasifica la línea '
                    'antes de medirla.'
                ),
            )
            return
        unidades = _unidades_compatibles(
            str(fila['unidad_base_producto']),
        )
        estado = {
            'id_transaccion': id_transaccion,
            'id_linea': id_linea,
            'nombre_producto': (
                fila.get('nombre_producto')
                or fila.get('nombre_original_ticket')
                or 'producto'
            ),
            'nombre_original_ticket': fila.get('nombre_original_ticket'),
            'importe_linea': fila.get('importe_linea'),
            'id_producto': fila.get('id_producto'),
            'unidad_base': fila['unidad_base_producto'],
            'unidad_base_producto': fila['unidad_base_producto'],
            'unidades_compatibles': unidades,
            'pagina': int(estado_pagina.get('pagina', 0)),
            'stage': 'await_quantity',
            'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
            'chat_id': query.message.chat_id,
            'message_id': query.message.message_id,
        }
        user_data['medida_actual'] = estado
        await query.answer()
        teclado_cancelar = InlineKeyboardMarkup([[
            InlineKeyboardButton(
                '‹ Cancelar',
                callback_data=f'med:cancel:{id_transaccion}:{id_linea}',
            ),
        ]])
        await _editar_mensaje_seguro(
            query,
            f'{_texto_contexto_medida(fila)}\n\n'
            'Escribe la cantidad comprada (por ejemplo, 0,5) y después '
            f'elige {", ".join(unidades)}.',
            teclado_cancelar,
        )
        return
    if accion == 'prev':
        ultima = linea.get('ultima_medida')
        if ultima is None:
            await query.answer('No hay una medida anterior.', show_alert=True)
            return
        if ultima.get('unidad_base') != linea.get('unidad_base_producto'):
            await query.answer(
                'La medida anterior usa otra unidad base.',
                show_alert=True,
            )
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
            nota=(
                'Medida aplazada. Puedes retomarla en '
                'Menú → Verificación → Sin medida.'
            ),
        )
        return
    await query.answer('Acción no disponible.', show_alert=True)


#----| Gestionar callbacks de líneas sin medida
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
    if not pagina_estado:
        await query.answer(
            'Esta lista ya no está activa. Abre de nuevo Sin medida.',
            show_alert=True,
        )
        return
    if pagina_estado and _estado_caducado(pagina_estado):
        user_data.pop('sin_medida_lista', None)
        await query.answer(
            'Esta lista caducó. Vuelve a abrir Sin medida.',
            show_alert=True,
        )
        return
    else:
        pagina = int(pagina_estado.get('pagina', 0))
    if pagina_estado and not _vista_medida_vigente(query, pagina_estado):
        await query.answer(
            'Esta página ya no está activa.', show_alert=True,
        )
        return
    if accion == 'line':
        await query.answer()
        await _mostrar_tarjeta_sin_medida(query, id_linea, pagina)
        return
    if accion == 'new':
        fila = await asyncio.to_thread(obtener_linea_sin_medida, id_linea)
        if fila is None:
            await query.answer('La línea ya no está pendiente.', show_alert=True)
            return
        if (
            not fila.get('id_producto')
            or fila.get('unidad_base_producto') not in ('kg', 'l', 'ud')
        ):
            await query.answer(
                'Primero vincula esta línea con un producto.',
                show_alert=True,
            )
            await _mostrar_tarjeta_sin_medida(
                query,
                id_linea,
                pagina,
                'No hay un producto vinculado; clasifica la línea antes de medirla.',
            )
            return
        unidades = _unidades_compatibles(
            str(fila['unidad_base_producto']),
        )
        user_data['medida_actual'] = {
            'id_linea': id_linea,
            'nombre_producto': (
                fila.get('nombre_producto')
                or fila.get('nombre_original_ticket')
                or 'producto'
            ),
            'nombre_original_ticket': fila.get('nombre_original_ticket'),
            'importe_linea': fila.get('importe_linea'),
            'id_producto': fila.get('id_producto'),
            'unidad_base': fila['unidad_base_producto'],
            'unidad_base_producto': fila['unidad_base_producto'],
            'unidades_compatibles': unidades,
            'pagina': pagina,
            'stage': 'await_quantity',
            'origen': 'sin_medida',
            'chat_id': query.message.chat_id,
            'message_id': query.message.message_id,
            'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
        }
        await query.answer()
        await _editar_mensaje_seguro(
            query,
            f'{_texto_contexto_medida(fila)}\n\n'
            'Escribe la cantidad comprada (por ejemplo, 0,5) y después '
            f'elige {", ".join(unidades)}.',
            InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    '‹ Cancelar', callback_data=f'sm:cancel:{id_linea}',
                ),
            ]]),
        )
        return
    if accion == 'cancel':
        estado = user_data.get('medida_actual', {})
        if (_estado_caducado(estado)
                or not _vista_medida_vigente(query, estado)
                or estado.get('origen') != 'sin_medida'
                or estado.get('stage') not in ('await_quantity', 'await_unit')
                or int(estado.get('id_linea', -1)) != id_linea):
            user_data.pop('medida_actual', None)
            await query.answer(
                'Entrada caducada. Puedes retomarla en '
                'Menú → Verificación → Sin medida.',
                show_alert=True,
            )
            return
        user_data.pop('medida_actual', None)
        await query.answer()
        await _mostrar_tarjeta_sin_medida(
            query, id_linea, int(estado.get('pagina', pagina)),
            'Entrada cancelada. Puedes retomarla en '
            'Menú → Verificación → Sin medida.',
        )
        return
    if accion == 'unit':
        estado = user_data.get('medida_actual', {})
        if (_estado_caducado(estado)
                or not _vista_medida_vigente(query, estado)
                or estado.get('origen') != 'sin_medida'
                or estado.get('stage') != 'await_unit'
                or int(estado.get('id_linea', -1)) != id_linea):
            user_data.pop('medida_actual', None)
            await query.answer('La entrada de medida caducó.', show_alert=True)
            return
        unidad = partes[3] if len(partes) == 4 else ''
        if unidad not in _unidades_compatibles(estado.get('unidad_base')):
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
        if (
            not fila.get('id_producto')
            or fila.get('unidad_base_producto') not in ('kg', 'l', 'ud')
        ):
            await query.answer(
                'Primero vincula esta línea con un producto.',
                show_alert=True,
            )
            await _mostrar_tarjeta_sin_medida(
                query,
                id_linea,
                pagina,
                'No hay un producto vinculado; clasifica la línea antes de medirla.',
            )
            return
        ultima = (
            await asyncio.to_thread(ultima_medida_alias, int(id_alias))
            if id_alias is not None else None
        )
        if ultima is None:
            await query.answer('No hay una medida anterior.', show_alert=True)
            await _mostrar_tarjeta_sin_medida(query, id_linea, pagina)
            return
        if ultima.get('unidad_base') != fila.get('unidad_base_producto'):
            await query.answer(
                'La medida anterior usa otra unidad base.',
                show_alert=True,
            )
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
        await query.answer()
        await _editar_mensaje_seguro(
            query,
            '¿Dejar de pedir esta medida? El ticket se conserva; solo se '
            'descarta la medida de esta línea.',
            InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    'Sí, dejar de pedirla',
                    callback_data=f'sm:skipyes:{id_linea}',
                )],
                [InlineKeyboardButton(
                    '‹ Cancelar', callback_data=f'sm:line:{id_linea}',
                )],
            ]),
        )
        return
    if accion == 'skipyes':
        resultado = await asyncio.to_thread(
            descartar_medida_linea, id_linea,
        )
        if not resultado:
            await query.answer(
                'No se pudo dejar de pedir la medida.',
                show_alert=True,
            )
            await _mostrar_lista_sin_medida(query, context, pagina)
            return
        await query.answer()
        await _mostrar_lista_sin_medida(query, context, pagina)
        return
    await query.answer('Acción no disponible.', show_alert=True)


#----| Mostrar la vista previa de una compra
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


#----| Crear el teclado de edición de compra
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


#----| Mostrar el detalle del alias
async def _mostrar_detalle_alias(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        estado: dict[str, Any]) -> None:
    await _mostrar_detalle_pendiente(
        query, context, 'alias', int(estado['id_item']), int(estado['pagina']),
    )


#----| Iniciar el bot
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
    from src.bot.menu import TEXTO_AYUDA

    await update.message.reply_text(
        TEXTO_AYUDA, reply_markup=_teclado_principal(),
    )


#----| Mostrar la ayuda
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
    from src.bot.menu import TEXTO_AYUDA

    await update.message.reply_text(
        TEXTO_AYUDA, reply_markup=_teclado_principal(),
    )


#----| Preparar una compra manual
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
        #Así el estado por usuario conserva el flujo mientras llega el callback.
        _obtener_user_data(context)['compra_manual'] = estado
        await _mostrar_borrador_compra(context, estado, True)
    except Exception:
        logger.exception('[BOT] Error al preparar compra manual')
        await update.message.reply_text(
            'No se pudo interpretar la compra. Inténtalo de nuevo.'
        )
