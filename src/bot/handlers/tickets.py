"""Recepcion, clasificacion y reintento de tickets."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
import asyncio
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
import time
from typing import Any
#--| Terceros
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.bot.formateo import (
    resumen_ticket,
    resumen_clasificacion,
    _formatear_importe,
    lista_tickets_revisar,
)
from src.database.conexdb import gestionar_conexion
from src.database.transacciones import (
    listar_tickets_subidos,
    listar_transacciones_revisar,
    obtener_detalle_ticket_subido,
)
from src.database.tickets_pendientes import (
    crear_pendiente,
    marcar_procesado,
    obtener_pendiente,
)
from src.servicios.pendientes import clasificar_pendientes
from src.servicios.tickets import (
    corregir_ticket_revision,
    obtener_ticket_revision,
)
from src.servicios.tickets_pendientes import procesar_pendiente, reintentar_pendientes
from src.bot.handlers.common import (
    _lock_clasificar,
    _tickets_aviso_agotado,
    logger,
)
from src.bot.handlers.common import (
    _crear_descargador,
    _limpiar_espera_nombre,
    _editar_mensaje_seguro,
    _estado_caducado,
    _obtener_user_data,
    _renovar_estado,
)
from src.bot.handlers.compra import (
    _preguntar_medidas,
)



#----| Clasificar pendientes y preparar el resumen
async def _clasificar_y_resumir() -> str:
    resultado = await asyncio.to_thread(clasificar_pendientes)
    return resumen_clasificacion(resultado)


#----| Clasificar pendientes después de procesar un ticket
async def _clasificar_tras_ticket(bot: Any, chat_id: int) -> None:
    """Clasifica pendientes tras guardar un ticket sin bloquear otros intentos."""
    # Evita que una foto nueva lance otra clasificación mientras una sigue activa.
    if _lock_clasificar.locked():
        return
    try:
        async with _lock_clasificar:
            resultado = await asyncio.to_thread(clasificar_pendientes)
        if resultado.get('grupos_procesados', 0) > 0 or resultado.get('lineas_asignadas', 0) > 0:
            await bot.send_message(chat_id=chat_id, text=resumen_clasificacion(resultado))
    except Exception:
        logger.exception('[BOT] Error al clasificar después de procesar ticket')


#----| Crear teclado de tickets por revisar
def _teclado_tickets_revisar(
        filas: list[dict[str, Any]],
        offset: int,
        hay_siguiente: bool) -> InlineKeyboardMarkup:
    botones = [
        [InlineKeyboardButton(
            f'#{fila["id_transaccion"]} · '
            f'{fila.get("nombre_establecimiento") or "Comercio desconocido"}',
            callback_data=f'rt:open:{fila["id_transaccion"]}',
        )]
        for fila in filas
    ]
    navegacion = []
    if offset > 0:
        navegacion.append(InlineKeyboardButton(
            '‹ Anterior', callback_data=f'rt:list:{max(0, offset - 10)}',
        ))
    if hay_siguiente:
        navegacion.append(InlineKeyboardButton(
            'Siguiente ›', callback_data=f'rt:list:{offset + 10}',
        ))
    if navegacion:
        botones.append(navegacion)
    botones.append([InlineKeyboardButton(
        '‹ Tickets', callback_data='m:tickets',
    )])
    return InlineKeyboardMarkup(botones)


#----| Mostrar lista de tickets por revisar
async def mostrar_tickets_revisar(
        destino: Any,
        offset: int = 0,
        mensaje_nuevo: bool = False,
        user_data: dict[str, Any] | None = None) -> None:
    resultados = await asyncio.to_thread(
        listar_transacciones_revisar, 11, offset,
    )
    hay_siguiente = len(resultados) > 10
    filas = resultados[:10]
    texto = lista_tickets_revisar(filas)
    teclado = _teclado_tickets_revisar(filas, offset, hay_siguiente)
    if mensaje_nuevo:
        mensaje = await destino.reply_text(texto, reply_markup=teclado)
    else:
        await _editar_mensaje_seguro(destino, texto, teclado)
        mensaje = getattr(destino, 'message', None)
    if user_data is not None and mensaje is not None:
        user_data['tickets_revision_lista'] = {
            'offset': offset,
            'chat_id': mensaje.chat_id,
            'message_id': mensaje.message_id,
            'expira_en': time.time() + 900,
        }


#----| Crear teclado del historial de tickets
def _teclado_tickets_subidos(
        filas: list[dict[str, Any]],
        offset: int,
        hay_siguiente: bool) -> InlineKeyboardMarkup:
    botones = [
        [InlineKeyboardButton(
            f'#{fila["id_transaccion"]} · '
            f'{fila.get("nombre_establecimiento") or "Comercio desconocido"}',
            callback_data=f'th:open:{fila["id_transaccion"]}',
        )]
        for fila in filas
    ]
    navegacion = []
    if offset > 0:
        navegacion.append(InlineKeyboardButton(
            '‹ Anterior',
            callback_data=f'th:list:{max(0, offset - 10)}',
        ))
    if hay_siguiente:
        navegacion.append(InlineKeyboardButton(
            'Siguiente ›',
            callback_data=f'th:list:{offset + 10}',
        ))
    if navegacion:
        botones.append(navegacion)
    botones.append([InlineKeyboardButton(
        '‹ Tickets', callback_data='m:tickets',
    )])
    return InlineKeyboardMarkup(botones)


#----| Mostrar lista del historial de tickets
async def mostrar_tickets_subidos(
        destino: Any,
        offset: int = 0,
        mensaje_nuevo: bool = False,
        user_data: dict[str, Any] | None = None) -> None:
    resultados = await asyncio.to_thread(
        listar_tickets_subidos, 11, offset,
    )
    hay_siguiente = len(resultados) > 10
    filas = resultados[:10]
    if not filas:
        texto = 'Todavía no hay tickets subidos.'
    else:
        lineas = ['Tickets subidos:']
        for fila in filas:
            estado = (
                'Pendiente de revisión'
                if fila.get('estado') == 'revisar'
                else 'Procesado'
            )
            establecimiento = (
                fila.get('nombre_establecimiento')
                or 'Comercio desconocido'
            )
            lineas.append(
                f'#{fila["id_transaccion"]} · '
                f'{fila.get("fecha_hora")} · '
                f'{establecimiento} · '
                f'{_formatear_importe(fila["importe_total"])} € · '
                f'{estado}'
            )
        texto = '\n'.join(lineas)
    teclado = _teclado_tickets_subidos(filas, offset, hay_siguiente)
    if mensaje_nuevo:
        mensaje = await destino.reply_text(texto, reply_markup=teclado)
    else:
        await _editar_mensaje_seguro(destino, texto, teclado)
        mensaje = getattr(destino, 'message', None)
    if user_data is not None and mensaje is not None:
        user_data['tickets_historial_lista'] = {
            'offset': offset,
            'chat_id': mensaje.chat_id,
            'message_id': mensaje.message_id,
            'expira_en': time.time() + 900,
        }


#----| Mostrar detalle de un ticket subido
async def mostrar_detalle_ticket_subido(
        destino: Any,
        id_transaccion: int,
        lista_offset: int = 0,
        chat_id: int | None = None,
        message_id: int | None = None) -> None:
    ticket = await asyncio.to_thread(
        obtener_detalle_ticket_subido, id_transaccion,
    )
    if ticket is None:
        await _editar_mensaje_seguro(
            destino,
            'Este ticket ya no está disponible.',
            InlineKeyboardMarkup([[InlineKeyboardButton(
                '‹ Lista',
                callback_data=f'th:list:{lista_offset}',
            )]]),
            **({'chat_id': chat_id, 'message_id': message_id}
               if chat_id is not None and message_id is not None else {}),
        )
        return
    estado = (
        'Pendiente de revisión'
        if ticket.get('estado') == 'revisar'
        else 'Procesado'
    )
    texto = (
        f'Ticket #{ticket["id_transaccion"]}\n'
        f'Comercio: {ticket.get("nombre_establecimiento") or "Sin identificar"}\n'
        f'Fecha: {ticket.get("fecha_hora")}\n'
        f'Total: {_formatear_importe(ticket["importe_total"])} €\n'
        f'Estado: {estado}'
    )
    if ticket['lineas']:
        detalle_lineas = []
        for linea in ticket['lineas']:
            nombre = (
                linea.get('nombre_producto')
                or linea.get('nombre_original_ticket')
                or 'Línea sin nombre'
            )
            cantidad = (
                f'{linea["cantidad"]} '
                f'{linea.get("unidad_medida") or ""}'
            ).strip()
            detalle_lineas.append(
                f'#{linea["id_linea"]} · {nombre} · {cantidad} · '
                f'{_formatear_importe(linea["importe_linea"])} €'
            )
        texto += '\n\nLíneas:\n' + '\n'.join(detalle_lineas)
    else:
        texto += '\n\nNo hay líneas guardadas.'
    await _editar_mensaje_seguro(
        destino,
        texto,
        InlineKeyboardMarkup([[
            InlineKeyboardButton(
                '‹ Lista',
                callback_data=f'th:list:{lista_offset}',
            ),
        ]]),
    )


#----| Preparar valores de vista previa del ticket
def _valores_revision_ticket(
        ticket: dict[str, Any],
        estado: dict[str, Any]) -> tuple[Decimal, list[dict[str, Any]]]:
    importe_total = Decimal(str(
        estado.get('importe_total', ticket['importe_total']),
    ))
    cambios = estado.get('cambios_lineas', {})
    lineas = []
    for linea in ticket['lineas']:
        linea_actual = dict(linea)
        cambio = cambios.get(str(linea['id_linea']), {})
        linea_actual.update(cambio)
        lineas.append(linea_actual)
    return importe_total, lineas


#----| Preparar los cambios locales de una línea
def _obtener_cambio_linea_revision(
        estado: dict[str, Any],
        ticket: dict[str, Any],
        id_linea: int) -> dict[str, Any]:
    linea = next(
        (
            fila for fila in ticket['lineas']
            if int(fila['id_linea']) == id_linea
        ),
        None,
    )
    if linea is None:
        raise LookupError('La línea ya no pertenece al ticket')
    cambio = estado.setdefault('cambios_lineas', {}).setdefault(
        str(id_linea), {},
    )
    for campo in (
        'nombre_original_ticket', 'importe_linea', 'cantidad',
        'unidad_medida',
    ):
        cambio.setdefault(campo, linea[campo])
    return cambio


#----| Mostrar detalle y vista previa del ticket
async def _mostrar_detalle_revision_ticket(
        destino: Any,
        estado: dict[str, Any],
        chat_id: int | None = None,
        message_id: int | None = None,
        nota: str | None = None) -> None:
    id_transaccion = int(estado['id_transaccion'])
    ticket = await asyncio.to_thread(obtener_ticket_revision, id_transaccion)
    if ticket is None:
        await _editar_mensaje_seguro(
            destino,
            'Este ticket ya no está pendiente de revisión.',
            InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    '‹ Lista',
                    callback_data=(
                        f'rt:list:{int(estado.get("lista_offset", 0))}'
                    ),
                ),
            ]]),
            **({'chat_id': chat_id, 'message_id': message_id}
               if chat_id is not None and message_id is not None else {}),
        )
        return
    importe_total, lineas = _valores_revision_ticket(ticket, estado)
    suma_lineas = sum(
        Decimal(str(linea['importe_linea'])) for linea in lineas
    )
    diferencia = abs(importe_total - suma_lineas)
    texto = (
        f'Ticket #{id_transaccion}\n'
        f'Comercio: {ticket.get("nombre_establecimiento") or "Sin identificar"}\n'
        f'Fecha: {ticket.get("fecha_hora")}\n'
        'Total guardado: '
        f'{_formatear_importe(ticket["importe_total"])} €\n'
        f'Total en vista previa: {_formatear_importe(importe_total)} €\n'
        f'Suma de líneas: {_formatear_importe(suma_lineas)} €\n'
        f'Diferencia: {_formatear_importe(diferencia)} €'
    )
    if lineas:
        detalle_lineas = []
        for linea in lineas:
            cantidad = f'{linea["cantidad"]} {linea.get("unidad_medida") or ""}'.strip()
            detalle_lineas.append(
                f'#{linea["id_linea"]} · '
                f'{linea["nombre_original_ticket"]} · {cantidad} · '
                f'pagado {_formatear_importe(linea["importe_linea"])} €'
            )
        texto = f'{texto}\n\nLíneas:\n' + '\n'.join(detalle_lineas)
    else:
        texto = f'{texto}\n\nNo hay líneas guardadas.'
    if nota:
        texto = f'{nota}\n\n{texto}'

    botones = [
        [InlineKeyboardButton(
            'Corregir total', callback_data=f'rt:field:total:{id_transaccion}',
        )],
    ]
    botones.extend([
        [InlineKeyboardButton(
            f'Corregir línea #{linea["id_linea"]}',
            callback_data=(
                f'rt:line:{id_transaccion}:{linea["id_linea"]}'
            ),
        )]
        for linea in lineas
    ])
    if estado.get('cambios_lineas') or 'importe_total' in estado:
        botones.append([
            InlineKeyboardButton(
                '💾 Guardar',
                callback_data=f'rt:save:{id_transaccion}',
            ),
            InlineKeyboardButton(
                'Cancelar', callback_data=f'rt:cancel:{id_transaccion}',
            ),
        ])
    botones.append([
        InlineKeyboardButton(
            '‹ Lista',
            callback_data=(
                f'rt:list:{int(estado.get("lista_offset", 0))}'
            ),
        ),
    ])
    markup = InlineKeyboardMarkup(botones)
    if chat_id is not None and message_id is not None:
        await _editar_mensaje_seguro(
            destino, texto, markup,
            chat_id=chat_id, message_id=message_id,
        )
    else:
        await _editar_mensaje_seguro(destino, texto, markup)


#----| Gestionar callbacks de revisión de tickets
async def manejar_callback_revision_ticket(
        update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    if (
        update.effective_user is None
        or update.effective_user.id != settings.TELEGRAM_USER_ID
    ):
        await query.answer()
        return
    partes = (query.data or '').split(':')
    user_data = _obtener_user_data(context)
    respuesta_enviada = False
    try:
        if len(partes) == 3 and partes[0] == 'th' and partes[1] == 'list':
            user_data.pop('tickets_historial_lista', None)
            await query.answer()
            respuesta_enviada = True
            await mostrar_tickets_subidos(
                query, int(partes[2]), user_data=user_data,
            )
            return
        if len(partes) == 3 and partes[0] == 'th' and partes[1] == 'open':
            id_transaccion = int(partes[2])
            estado_lista = user_data.get('tickets_historial_lista', {})
            if (
                _estado_caducado(estado_lista)
                or estado_lista.get('chat_id') != query.message.chat_id
                or estado_lista.get('message_id') != query.message.message_id
            ):
                await query.answer(
                    'La lista caducó. Abre Menú → Tickets → Ver tickets subidos.',
                    show_alert=True,
                )
                return
            filas_actuales = await asyncio.to_thread(
                listar_tickets_subidos,
                11,
                int(estado_lista.get('offset', 0)),
            )
            if id_transaccion not in {
                int(fila['id_transaccion']) for fila in filas_actuales[:10]
            }:
                await query.answer(
                    'Este ticket ya no está en la lista actual.',
                    show_alert=True,
                )
                return
            await query.answer()
            respuesta_enviada = True
            await mostrar_detalle_ticket_subido(
                query,
                id_transaccion,
                lista_offset=int(estado_lista.get('offset', 0)),
            )
            return
        if len(partes) == 3 and partes[1] == 'list':
            user_data.pop('ticket_revision', None)
            await query.answer()
            respuesta_enviada = True
            await mostrar_tickets_revisar(
                query, int(partes[2]), user_data=user_data,
            )
            return
        if len(partes) == 3 and partes[1] == 'open':
            id_transaccion = int(partes[2])
            estado_lista = user_data.get('tickets_revision_lista', {})
            if (
                _estado_caducado(estado_lista)
                or estado_lista.get('chat_id') != query.message.chat_id
                or estado_lista.get('message_id') != query.message.message_id
            ):
                await query.answer(
                    'La lista caducó. Abre Menú → Tickets → Revisar.',
                    show_alert=True,
                )
                return
            filas_actuales = await asyncio.to_thread(
                listar_transacciones_revisar,
                11,
                int(estado_lista.get('offset', 0)),
            )
            if id_transaccion not in {
                int(fila['id_transaccion']) for fila in filas_actuales[:10]
            }:
                await query.answer(
                    'Este ticket ya no está en la lista actual.',
                    show_alert=True,
                )
                return
            ticket = await asyncio.to_thread(
                obtener_ticket_revision, id_transaccion,
            )
            if ticket is None:
                await query.answer(
                    'Este ticket ya no está pendiente.', show_alert=True,
                )
                return
            estado = {
                'id_transaccion': id_transaccion,
                'lista_offset': int(estado_lista.get('offset', 0)),
                'stage': 'detail',
                'chat_id': query.message.chat_id,
                'message_id': query.message.message_id,
                'expira_en': time.time() + 900,
            }
            user_data.pop('tickets_revision_lista', None)
            user_data['ticket_revision'] = estado
            await query.answer()
            respuesta_enviada = True
            await _mostrar_detalle_revision_ticket(query, estado)
            return
        if len(partes) < 3 or partes[0] != 'rt':
            await query.answer('Acción de revisión no válida.', show_alert=True)
            return
        estado = user_data.get('ticket_revision', {})
        indice_id = 3 if partes[1] == 'field' else 2
        if len(partes) <= indice_id:
            await query.answer('Acción de revisión no válida.', show_alert=True)
            return
        id_transaccion = int(partes[indice_id])
        if (
            _estado_caducado(estado)
            or int(estado.get('id_transaccion', -1)) != id_transaccion
            or estado.get('chat_id') != query.message.chat_id
            or estado.get('message_id') != query.message.message_id
        ):
            await query.answer(
                'Esta vista ya no está activa. Abre Menú → Tickets → Revisar.',
                show_alert=True,
            )
            return
        await query.answer()
        respuesta_enviada = True
        if len(partes) == 4 and partes[1] == 'field':
            if partes[2] != 'total':
                await _editar_mensaje_seguro(
                    query, 'Campo no disponible.',
                )
                return
            if estado.get('stage') != 'detail':
                await _editar_mensaje_seguro(
                    query, 'Esta edición ya no está activa.',
                )
                return
            estado['stage'] = 'await_total'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(
                query,
                'Escribe el total corregido, incluso 0,00 €. '
                'No se guardará hasta que pulses Guardar.',
                InlineKeyboardMarkup([[
                    InlineKeyboardButton(
                        '‹ Volver', callback_data=f'rt:back:{id_transaccion}',
                    ),
                ]]),
            )
            return
        if len(partes) == 4 and partes[1] == 'line':
            if (
                estado.get('stage') not in ('detail', 'line_unit_select')
                or (
                    estado.get('stage') == 'line_unit_select'
                    and int(estado.get('id_linea', -1))
                    != int(partes[3])
                )
            ):
                await _editar_mensaje_seguro(
                    query, 'Esta línea ya no está activa.',
                )
                return
            id_linea = int(partes[3])
            ticket = await asyncio.to_thread(
                obtener_ticket_revision, id_transaccion,
            )
            if ticket is None or all(
                int(fila['id_linea']) != id_linea
                for fila in ticket['lineas']
            ):
                raise LookupError('La línea ya no pertenece al ticket')
            estado['id_linea'] = id_linea
            estado['stage'] = 'line_detail'
            _renovar_estado(estado)
            await query.edit_message_text(
                f'¿Qué dato de la línea #{id_linea} quieres corregir?',
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton(
                        'Texto del ticket',
                        callback_data=(
                            f'rt:field:name:{id_transaccion}:{id_linea}'
                        ),
                    )],
                    [InlineKeyboardButton(
                        'Importe pagado',
                        callback_data=(
                            f'rt:field:amount:{id_transaccion}:{id_linea}'
                        ),
                    )],
                    [InlineKeyboardButton(
                        'Cantidad',
                        callback_data=(
                            f'rt:field:quantity:{id_transaccion}:{id_linea}'
                        ),
                    )],
                    [InlineKeyboardButton(
                        'Unidad',
                        callback_data=(
                            f'rt:field:unit:{id_transaccion}:{id_linea}'
                        ),
                    )],
                    [InlineKeyboardButton(
                        '‹ Volver',
                        callback_data=f'rt:back:{id_transaccion}',
                    )],
                ]),
            )
            return
        if len(partes) == 5 and partes[1] == 'field':
            if estado.get('stage') != 'line_detail':
                await _editar_mensaje_seguro(
                    query, 'Esta edición de línea ya no está activa.',
                )
                return
            campo, id_linea = partes[2], int(partes[4])
            if campo == 'unit':
                ticket = await asyncio.to_thread(
                    obtener_ticket_revision, id_transaccion,
                )
                if ticket is None:
                    raise LookupError(
                        'El ticket ya no está pendiente de revisión',
                    )
                if all(
                    int(fila['id_linea']) != id_linea
                    for fila in ticket['lineas']
                ):
                    raise LookupError('La línea ya no pertenece al ticket')
                botones_unidad = [
                    [InlineKeyboardButton(
                        unidad,
                        callback_data=(
                            f'rt:unit:{id_transaccion}:{id_linea}:{unidad}'
                        ),
                    )]
                    for unidad in ('kg', 'g', 'l', 'ml', 'ud')
                ]
                botones_unidad.append([InlineKeyboardButton(
                    'Sin unidad',
                    callback_data=(
                        f'rt:unit:{id_transaccion}:{id_linea}:none'
                    ),
                )])
                botones_unidad.append([InlineKeyboardButton(
                    '‹ Volver',
                    callback_data=f'rt:line:{id_transaccion}:{id_linea}',
                )])
                estado['stage'] = 'line_unit_select'
                estado['id_linea'] = id_linea
                _renovar_estado(estado)
                await query.edit_message_text(
                    f'Selecciona la unidad correcta de la línea #{id_linea}:',
                    reply_markup=InlineKeyboardMarkup(botones_unidad),
                )
                return
            if campo not in ('name', 'amount', 'quantity'):
                await _editar_mensaje_seguro(
                    query, 'Campo no disponible.',
                )
                return
            estado['id_linea'] = id_linea
            estado['stage'] = {
                'name': 'await_line_name',
                'amount': 'await_line_amount',
                'quantity': 'await_line_quantity',
            }[campo]
            _renovar_estado(estado)
            instruccion = (
                'Escribe el texto correcto de la línea (máximo 255 caracteres).'
                if campo == 'name'
                else (
                    'Escribe la cantidad correcta (mayor que cero; '
                    'hasta tres decimales).'
                    if campo == 'quantity'
                    else 'Escribe el importe pagado de esta línea, incluso 0,00 €.'
                )
            )
            await _editar_mensaje_seguro(
                query,
                f'{instruccion} No se guardará hasta que pulses Guardar.',
                InlineKeyboardMarkup([[
                    InlineKeyboardButton(
                        '‹ Volver', callback_data=f'rt:back:{id_transaccion}',
                    ),
                ]]),
            )
            return
        if len(partes) == 5 and partes[1] == 'unit':
            id_linea = int(partes[3])
            unidad = None if partes[4] == 'none' else partes[4]
            if (
                estado.get('stage') != 'line_unit_select'
                or int(estado.get('id_linea', -1)) != id_linea
                or unidad not in (None, 'kg', 'g', 'l', 'ml', 'ud')
            ):
                await _editar_mensaje_seguro(
                    query, 'Esta selección de unidad ya no está activa.',
                )
                return
            ticket = await asyncio.to_thread(
                obtener_ticket_revision, id_transaccion,
            )
            if ticket is None:
                raise LookupError(
                    'El ticket ya no está pendiente de revisión',
                )
            cambio = _obtener_cambio_linea_revision(
                estado, ticket, id_linea,
            )
            cambio['unidad_medida'] = unidad
            estado['stage'] = 'detail'
            estado.pop('id_linea', None)
            _renovar_estado(estado)
            await _mostrar_detalle_revision_ticket(
                query, estado, nota='Vista previa; aún no se ha guardado.',
            )
            return
        if len(partes) == 3 and partes[1] == 'back':
            estado['stage'] = 'detail'
            estado.pop('id_linea', None)
            _renovar_estado(estado)
            await _mostrar_detalle_revision_ticket(query, estado)
            return
        if len(partes) == 3 and partes[1] == 'cancel':
            if estado.get('stage') != 'detail':
                await _editar_mensaje_seguro(
                    query, 'Esta vista previa ya no está activa.',
                )
                return
            estado.pop('importe_total', None)
            estado.pop('cambios_lineas', None)
            estado['stage'] = 'detail'
            estado.pop('id_linea', None)
            _renovar_estado(estado)
            await _mostrar_detalle_revision_ticket(
                query, estado, nota='Edición cancelada; no se guardó ningún cambio.',
            )
            return
        if len(partes) == 3 and partes[1] == 'save':
            if estado.get('stage') != 'detail':
                await _editar_mensaje_seguro(
                    query, 'Esta vista previa ya no está activa.',
                )
                return
            ticket = await asyncio.to_thread(
                obtener_ticket_revision, id_transaccion,
            )
            if ticket is None:
                user_data.pop('ticket_revision', None)
                await _editar_mensaje_seguro(
                    query, 'Este ticket ya no está pendiente de revisión.',
                    InlineKeyboardMarkup([[
                        InlineKeyboardButton(
                            '‹ Lista',
                            callback_data=(
                                f'rt:list:{int(estado.get("lista_offset", 0))}'
                            ),
                        ),
                    ]]),
                )
                return
            importe_total, lineas = _valores_revision_ticket(ticket, estado)
            cambios = [
                {
                    'id_linea': int(linea['id_linea']),
                    'nombre_original_ticket': str(
                        linea['nombre_original_ticket'],
                    ),
                    'importe_linea': Decimal(str(linea['importe_linea'])),
                    'cantidad': Decimal(str(linea['cantidad'])),
                    'unidad_medida': linea['unidad_medida'],
                }
                for linea in lineas
                if str(linea['id_linea']) in estado.get('cambios_lineas', {})
            ]
            resultado = await asyncio.to_thread(
                corregir_ticket_revision,
                id_transaccion,
                importe_total,
                cambios,
            )
            if resultado is None:
                raise LookupError(
                    'El ticket ya no está pendiente de revisión',
                )
            user_data.pop('ticket_revision', None)
            estado_texto = (
                'El ticket sigue en revisión.'
                if resultado['estado'] == 'revisar'
                else 'El ticket ya cuadra y salió de revisión.'
            )
            texto = (
                f'Corrección guardada. {estado_texto}\n'
                f'Total: {_formatear_importe(resultado["importe_total"])} € · '
                f'Suma de líneas: {_formatear_importe(resultado["suma_lineas"])} € · '
                f'Diferencia: {_formatear_importe(resultado["diferencia"])} €'
            )
            await _editar_mensaje_seguro(
                query,
                texto,
                InlineKeyboardMarkup([[
                    InlineKeyboardButton(
                        '‹ Lista',
                        callback_data=(
                            f'rt:list:{int(estado.get("lista_offset", 0))}'
                        ),
                    ),
                    InlineKeyboardButton(
                        '‹ Tickets', callback_data='m:tickets',
                    ),
                ]]),
            )
            return
        await _editar_mensaje_seguro(
            query, 'Acción de revisión no disponible.',
        )
    except (InvalidOperation, ValueError, LookupError) as error:
        logger.warning(
            '[BOT] No se pudo aplicar la acción de revisión: %s', error,
        )
        if respuesta_enviada:
            await _editar_mensaje_seguro(query, str(error))
        else:
            await query.answer(str(error), show_alert=True)
    except Exception:
        logger.exception('[BOT] Error al gestionar revisión de ticket')
        if respuesta_enviada:
            await _editar_mensaje_seguro(
                query, 'No se pudo completar la revisión del ticket.',
            )
        else:
            await query.answer(
                'No se pudo completar la revisión del ticket.',
                show_alert=True,
            )


#----| Procesar texto de edición de un ticket
async def manejar_texto_revision_ticket(
        update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    estado = _obtener_user_data(context).get('ticket_revision', {})
    if estado.get('stage') not in (
        'await_total', 'await_line_name', 'await_line_amount',
        'await_line_quantity',
    ):
        return False
    if update.message is None or update.message.chat_id != estado.get('chat_id'):
        return False
    if _estado_caducado(estado):
        context.user_data.pop('ticket_revision', None)
        await update.message.reply_text(
            'La edición caducó. Abre Menú → Tickets → Revisar.',
        )
        return True
    texto = (update.message.text or '').strip()
    stage = estado['stage']
    if stage in ('await_total', 'await_line_amount'):
        entrada = texto.replace('€', '').replace(' ', '')
        if ',' in entrada:
            entrada = entrada.replace('.', '').replace(',', '.')
        try:
            importe = Decimal(entrada)
            if (
                not importe.is_finite()
                or importe < 0
                or importe.as_tuple().exponent < -2
            ):
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            await update.message.reply_text(
                'Escribe un importe no negativo con hasta dos decimales.',
            )
            return True
        if stage == 'await_total':
            estado['importe_total'] = str(importe)
        else:
            ticket = await asyncio.to_thread(
                obtener_ticket_revision, int(estado['id_transaccion']),
            )
            if ticket is None:
                raise LookupError('El ticket ya no está en revisión')
            cambio = _obtener_cambio_linea_revision(
                estado, ticket, int(estado['id_linea']),
            )
            cambio['importe_linea'] = str(importe)
    elif stage == 'await_line_quantity':
        entrada = texto.replace(',', '.')
        try:
            cantidad = Decimal(entrada)
            if (
                not cantidad.is_finite()
                or cantidad <= 0
                or cantidad.as_tuple().exponent < -3
            ):
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            await update.message.reply_text(
                'Escribe una cantidad positiva con hasta tres decimales.',
            )
            return True
        ticket = await asyncio.to_thread(
            obtener_ticket_revision, int(estado['id_transaccion']),
        )
        if ticket is None:
            raise LookupError('El ticket ya no está en revisión')
        cambio = _obtener_cambio_linea_revision(
            estado, ticket, int(estado['id_linea']),
        )
        cambio['cantidad'] = str(cantidad)
    else:
        if not texto or len(texto) > 255:
            await update.message.reply_text(
                'Escribe un texto de línea de 1 a 255 caracteres.',
            )
            return True
        ticket = await asyncio.to_thread(
            obtener_ticket_revision, int(estado['id_transaccion']),
        )
        if ticket is None:
            raise LookupError('El ticket ya no está en revisión')
        cambio = _obtener_cambio_linea_revision(
            estado, ticket, int(estado['id_linea']),
        )
        cambio['nombre_original_ticket'] = texto
    estado['stage'] = 'detail'
    estado.pop('id_linea', None)
    _renovar_estado(estado)
    await _mostrar_detalle_revision_ticket(
        context.bot,
        estado,
        chat_id=int(estado['chat_id']),
        message_id=int(estado['message_id']),
        nota='Vista previa; aún no se ha guardado.',
    )
    return True


#----| Contar las líneas y alias de un producto
def _conteos_producto(id_producto: int) -> dict[str, int]:
    """Cuenta líneas y alias del producto antes de una fusión."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SELECT COUNT(*) FROM kina.lineas_ticket WHERE id_producto = %s;', (id_producto,))
            resultado_lineas = cursor.fetchone()
            if resultado_lineas is None:
                raise LookupError('No se pudo contar las líneas del producto')
            lineas = int(resultado_lineas[0])
            cursor.execute('SELECT COUNT(*) FROM kina.alias_productos WHERE id_producto = %s;', (id_producto,))
            resultado_alias = cursor.fetchone()
            if resultado_alias is None:
                raise LookupError('No se pudo contar los alias del producto')
            alias = int(resultado_alias[0])
            return {'lineas': lineas, 'alias': alias}


#----| Procesar una fotografía de ticket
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


#----| Reintentar tickets pendientes y notificar el resultado
async def reintentar_pendientes_job(
        context: ContextTypes.DEFAULT_TYPE) -> bool:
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
        return False
    hubo_error = False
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
                hubo_error = True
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
            hubo_error = True
            logger.exception(
                '[BOT] No se pudo notificar el resultado del pendiente %s',
                item.get('id_pendiente'),
            )
    return not hubo_error


#----| Cancelar el estado interactivo actual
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
    user_data.pop('ticket_revision', None)
    medida_cancelada = user_data.pop('medida_actual', None) is not None
    await update.message.reply_text(
        'Entrada cancelada. Puedes retomarla en '
        'Menú → Verificación → Sin medida, '
        'sin reenviar el ticket.'
        if medida_cancelada else 'Cancelado'
    )


#----| Clasificar las líneas pendientes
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


#----| Consultar los tickets que requieren revisión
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
        await mostrar_tickets_revisar(
            update.message,
            mensaje_nuevo=True,
            user_data=_obtener_user_data(context),
        )
    except Exception:
        logger.exception('[BOT] Error al listar tickets por revisar')
        await update.message.reply_text('No se pudieron consultar los tickets.')
