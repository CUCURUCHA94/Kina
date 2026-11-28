"""Manejadores asíncronos de comandos y mensajes del bot de Telegram."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import asyncio
import base64
import logging
from datetime import date, timedelta
from typing import Any, Optional
#--| Terceros
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.bot.formateo import (
    lista_pendientes_con_ids,
    lista_tickets_revisar,
    resumen_clasificacion,
    resumen_ticket,
    texto_gasto_mensual,
    texto_gasto_por_categoria,
    texto_gasto_por_establecimiento,
)
from src.database.transacciones import listar_transacciones_revisar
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
    listar_categorias,
    listar_pendientes_verificacion,
    listar_productos_similares,
    marcar_verificado,
    obtener_detalle_pendiente,
)
from src.servicios.tickets import procesar_ticket
from src.utils.logger import logger_personalizado
from src.bot import graficos

#----| Logger personalizado
# pylint: disable=unused-argument
logger: logging.Logger = logger_personalizado('bot-handler', 'handler.log')


## -- ## -- ## -- ## --| FUNCIONES AUXILIARES|-- ## -- ## -- ## -- ##
def _obtener_user_data(context: ContextTypes.DEFAULT_TYPE) -> dict[str, Any]:
    """Obtiene el diccionario user_data del contexto garantizando que no sea None."""
    if context.user_data is None:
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
    await update.message.reply_text(
        'Bot de gastos listo. Comandos disponibles:\n'
        '/start - Iniciar el bot\n'
        '/ayuda - Mostrar esta ayuda\n'
        '/clasificar - Clasificar líneas pendientes\n'
        '/revisar - Ver tickets por revisar\n'
        '/pendientes - Ver elementos por verificar\n'
        '/verificado <alias|producto> <id> - Marcar un elemento verificado\n'
        '/gasto [meses] - Consultar gastos mensuales (por defecto 6)\n'
        '/categorias - Gastos por categoría del mes actual\n'
        '/establecimientos - Gastos por establecimiento del mes actual'
    )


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
    await update.message.reply_text(
        'Comandos disponibles:\n'
        '/start - Iniciar el bot\n'
        '/ayuda - Mostrar esta ayuda\n'
        '/clasificar - Clasificar líneas pendientes\n'
        '/revisar - Ver tickets por revisar\n'
        '/pendientes - Ver elementos por verificar\n'
        '/verificado <alias|producto> <id> - Marcar un elemento verificado\n'
        '/gasto [meses] - Consultar gastos mensuales (por defecto 6)\n'
        '/categorias - Gastos por categoría del mes actual\n'
        '/establecimientos - Gastos por establecimiento del mes actual'
    )


#----| Procesar foto de ticket
async def manejar_foto(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Descarga una foto y procesa el ticket sin bloquear el bucle."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None or not update.message.photo:
        return
    try:
        archivo = await update.message.photo[-1].get_file()
        contenido = await archivo.download_as_bytearray()
        imagen_base64: str = base64.b64encode(contenido).decode('ascii')
        resultado = await asyncio.to_thread(procesar_ticket, imagen_base64)
        await update.message.reply_text(resumen_ticket(resultado))
    except Exception:
        logger.exception('[BOT] Error al procesar la foto del ticket')
        await update.message.reply_text(
            'No se pudo procesar la foto. Inténtalo de nuevo más tarde.'
        )


#----| Cancelar acción en curso
async def cmd_cancelar(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Limpia el estado de revisión pendiente y confirma la cancelación."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    user_data = _obtener_user_data(context)
    user_data.pop('pendientes_revision', None)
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
        resultado = await asyncio.to_thread(clasificar_pendientes)
        await update.message.reply_text(resumen_clasificacion(resultado))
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
        filas = await asyncio.to_thread(listar_transacciones_revisar)
        await _responder_en_trozos(update, lista_tickets_revisar(filas))
    except Exception:
        logger.exception('[BOT] Error al listar tickets por revisar')
        await update.message.reply_text('No se pudieron consultar los tickets.')


#----| Listar pendientes de verificación
async def _obtener_pendientes_pagina(
        pagina: int) -> tuple[list[dict[str, Any]], int, bool]:
    """Obtiene hasta 10 filas de la página solicitada e indica si hay siguiente."""
    pagina_actual: int = max(0, pagina)
    while True:
        filas: list[dict[str, Any]] = await asyncio.to_thread(
            listar_pendientes_verificacion,
            offset=pagina_actual * 10,
            limite=11,
        )
        hay_siguiente: bool = len(filas) > 10
        filas_pagina: list[dict[str, Any]] = filas[:10]
        if filas_pagina or pagina_actual == 0:
            return filas_pagina, pagina_actual, hay_siguiente
        pagina_actual -= 1


def _teclado_pendientes(
        filas: list[dict[str, Any]],
        pagina: int,
        hay_siguiente: bool = False) -> InlineKeyboardMarkup:
    """Construye el teclado numerado y los controles de paginación."""
    botones: list[list[InlineKeyboardButton]] = []
    for inicio in range(0, len(filas), 5):
        botones.append([
            InlineKeyboardButton(
                str(indice + 1),
                callback_data=f'v:{pagina}:{indice + 1}',
            )
            for indice in range(inicio, min(inicio + 5, len(filas)))
        ])
    botones.append([
        InlineKeyboardButton(
            '✅ Todos correctos', callback_data=f'ok:{pagina}',
        ),
    ])
    fila_paginacion: list[InlineKeyboardButton] = []
    if pagina > 0:
        fila_paginacion.append(
            InlineKeyboardButton('‹ Anterior', callback_data=f'p:{pagina - 1}'),
        )
    if hay_siguiente:
        fila_paginacion.append(
            InlineKeyboardButton('Siguiente ›', callback_data=f'p:{pagina + 1}'),
        )
    if fila_paginacion:
        botones.append(fila_paginacion)
    return InlineKeyboardMarkup(botones)


async def _mostrar_lista_pendientes(query: Any, pagina: int) -> None:
    """Edita el mensaje actual con la página solicitada."""
    filas, pagina_actual, hay_siguiente = await _obtener_pendientes_pagina(
        pagina,
    )
    if not filas:
        await _editar_mensaje_seguro(query, 'No hay pendientes 🎉')
        return
    texto = lista_pendientes_con_ids(filas, pagina_actual)[0]
    await _editar_mensaje_seguro(
        query,
        texto,
        _teclado_pendientes(filas, pagina_actual, hay_siguiente),
    )


def _texto_detalle_pendiente(detalle: dict[str, Any]) -> str:
    """Formatea el producto y los datos actuales para su revisión."""
    nombre_producto: str = str(detalle.get('nombre_estandar') or 'Sin producto')
    if detalle.get('alias'):
        titulo: str = f"{detalle['alias']} → {nombre_producto}"
    else:
        titulo = nombre_producto
    categoria: str = str(detalle.get('nombre_categoria') or 'Sin categoría')
    unidad: str = str(detalle.get('unidad_base') or 'Sin unidad')
    return f'{titulo}\nCategoría: {categoria}\nUnidad: {unidad}'


def _teclado_detalle() -> InlineKeyboardMarkup:
    """Construye las acciones de un pendiente."""
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton('✅ Correcto', callback_data='d:ok'),
            InlineKeyboardButton('Producto', callback_data='d:product'),
        ],
        [
            InlineKeyboardButton('Categoría', callback_data='d:category'),
            InlineKeyboardButton('Unidad', callback_data='d:unit'),
        ],
        [InlineKeyboardButton('‹ Volver', callback_data='d:back')],
    ])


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
    user_data = _obtener_user_data(context)
    user_data['pendientes_revision'] = {
        'stage': 'detail',
        'tipo': tipo,
        'id_item': id_item,
        'id_producto': detalle['id_producto'],
        'pagina': pagina,
        'chat_id': query.message.chat_id,
        'message_id': query.message.message_id,
    }
    await _editar_mensaje_seguro(
        query,
        _texto_detalle_pendiente(detalle),
        _teclado_detalle(),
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
        filas, pagina, hay_siguiente = await _obtener_pendientes_pagina(0)
        if not filas:
            await update.message.reply_text('No hay pendientes 🎉')
            return
        texto = lista_pendientes_con_ids(filas, pagina)[0]
        await update.message.reply_text(
            texto,
            reply_markup=_teclado_pendientes(filas, pagina, hay_siguiente),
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
    if dato.startswith(('d:', 'cat:', 'unit:', 'prod:')):
        estado_actual: dict[str, Any] = user_data.get(
            'pendientes_revision', {},
        )
        if not estado_actual:
            await query.answer(
                'Sesión caducada, usa /pendientes',
                show_alert=True,
            )
            return
    await query.answer()

    try:
        if dato.startswith('p:'):
            await _mostrar_lista_pendientes(query, int(dato.split(':')[1]))
            return
        if dato.startswith('v:'):
            _, pagina_txt, numero_txt = dato.split(':')
            pagina: int = int(pagina_txt)
            filas, pagina_actual, _ = await _obtener_pendientes_pagina(pagina)
            numero: int = int(numero_txt)
            if numero < 1 or numero > len(filas):
                await _mostrar_lista_pendientes(query, pagina_actual)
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
            pagina = int(dato.split(':')[1])
            filas, pagina_actual, _ = await _obtener_pendientes_pagina(pagina)
            for fila in filas:
                await _marcar_fila_verificada(fila)
            user_data.pop('pendientes_revision', None)
            await _mostrar_lista_pendientes(query, pagina_actual)
            return

        estado: dict[str, Any] = user_data.get(
            'pendientes_revision', {},
        )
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
            await _mostrar_lista_pendientes(query, pagina)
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
            botones.append([
                InlineKeyboardButton('‹ Volver', callback_data='d:back'),
            ])
            estado['stage'] = 'category_edit'
            await _editar_mensaje_seguro(
                query,
                'Selecciona la categoría:',
                InlineKeyboardMarkup(botones),
            )
            return
        if dato == 'd:unit':
            estado['stage'] = 'unit_edit'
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
                await _editar_mensaje_seguro(
                    query,
                    'Este producto no tiene un alias que se pueda reasignar.',
                    _teclado_detalle(),
                )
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
            await _editar_mensaje_seguro(
                query,
                'Selecciona el producto correcto:',
                InlineKeyboardMarkup(botones),
            )
            return
        if dato.startswith('cat:'):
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
                    reasignar_alias, int(estado['id_item']), id_producto,
                )
                await _mostrar_detalle_pendiente(
                    query, context, 'alias', int(estado['id_item']),
                    int(estado['pagina']),
                )
                return
        if dato.startswith('prod:'):
            if estado.get('stage') != 'product_edit':
                return
            seleccion: str = dato.split(':')[1]
            if seleccion == 'other':
                estado['stage'] = 'await_product_name'
                await _editar_mensaje_seguro(
                    query,
                    'Escribe el nombre del producto:',
                )
                return
            await asyncio.to_thread(
                reasignar_alias,
                int(estado['id_item']),
                int(seleccion),
            )
            await _mostrar_detalle_pendiente(
                query, context, 'alias', int(estado['id_item']),
                int(estado['pagina']),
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
    """Procesa el nombre escrito durante la reasignación de un alias."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    user_data = _obtener_user_data(context)
    estado: dict[str, Any] = user_data.get(
        'pendientes_revision', {},
    )
    if estado.get('stage') != 'await_product_name':
        return
    nombre_producto: str = normalizar_texto(update.message.text or '')
    if not nombre_producto:
        return
    try:
        id_producto = await asyncio.to_thread(
            buscar_producto_revision, nombre_producto,
        )
        if id_producto is not None:
            await asyncio.to_thread(
                reasignar_alias, int(estado['id_item']), id_producto,
            )
            await _mostrar_detalle_por_mensaje(context, estado)
            return
        categorias = await asyncio.to_thread(listar_categorias)
        if not categorias:
            raise RuntimeError('No hay categorías disponibles')
        estado['nombre_producto'] = nombre_producto
        estado['stage'] = 'new_category'
        botones = [
            [InlineKeyboardButton(
                str(categoria['nombre']),
                callback_data=f"cat:{categoria['id_categoria']}",
            )]
            for categoria in categorias
        ]
        botones.append([
            InlineKeyboardButton('‹ Volver', callback_data='d:back'),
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
        estado: dict[str, Any]) -> None:
    """Actualiza el mensaje del flujo tras procesar un nombre escrito."""
    detalle = await asyncio.to_thread(
        obtener_detalle_pendiente, 'alias', int(estado['id_item']),
    )
    if detalle is None:
        raise LookupError('No se encontró el alias seleccionado')
    estado['tipo'] = 'alias'
    estado['id_producto'] = int(detalle['id_producto'])
    estado['stage'] = 'detail'
    await _editar_mensaje_revision(
        context, estado, _texto_detalle_pendiente(detalle), _teclado_detalle(),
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
        filas = await asyncio.to_thread(gasto_por_mes, meses)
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
    hoy: date = date.today()
    fecha_desde: date = hoy.replace(day=1)
    fecha_hasta_consulta: date = hoy + timedelta(days=1)
    try:
        filas = await asyncio.to_thread(
            gasto_por_categoria,
            fecha_desde.isoformat(),
            fecha_hasta_consulta.isoformat(),
        )
        await _responder_en_trozos(
            update,
            texto_gasto_por_categoria(
                filas, fecha_desde.isoformat(), hoy.isoformat(),
            )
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
            fecha_desde.isoformat(),
            hoy.isoformat(),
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
    hoy: date = date.today()
    fecha_desde: date = hoy.replace(day=1)
    fecha_hasta_consulta: date = hoy + timedelta(days=1)
    try:
        filas = await asyncio.to_thread(
            gasto_por_establecimiento,
            fecha_desde.isoformat(),
            fecha_hasta_consulta.isoformat(),
        )
        await _responder_en_trozos(
            update,
            texto_gasto_por_establecimiento(
                filas, fecha_desde.isoformat(), hoy.isoformat(),
            )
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
            fecha_desde.isoformat(),
            hoy.isoformat(),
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
