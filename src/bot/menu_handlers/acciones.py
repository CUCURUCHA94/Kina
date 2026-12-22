"""Comandos y navegacion de los submenus."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
import time
#--| Terceros
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.bot.menu_handlers.shared import (
    CADUCIDAD_MENU_SEGUNDOS,
    logger,
)
from src.bot.menu_handlers.shared import (
    _editar,
    _teclado_principal,
    _teclado_volver_menu,
)
from src.bot.menu_handlers.texto import (
    _iniciar_busqueda_producto,
    manejar_seleccion_producto_menu,
    manejar_callback_busqueda,
)
from src.bot.menu_handlers.estadisticas import (
    _ejecutar_informe,
    _iniciar_periodo_personalizado,
    _mostrar_periodos,
)
from src.bot.handlers.pendientes_listas import (
    _mostrar_lista_sin_medida,
    abrir_pendientes,
)
from src.bot.handlers.tickets import (
    _clasificar_y_resumir,
    mostrar_tickets_revisar,
    mostrar_tickets_subidos,
    reintentar_pendientes_job,
)
from src.bot.handlers.common import _obtener_user_data



#----| Construir el teclado de estadísticas
def _teclado_estadisticas() -> InlineKeyboardMarkup:
    return _teclado_volver_menu([
        [InlineKeyboardButton(
            '📅 Gasto mensual', callback_data='m:expense',
        )],
        [InlineKeyboardButton(
            '🏷️ Por categoría', callback_data='m:category',
        )],
        [InlineKeyboardButton(
            '🏪 Por establecimiento', callback_data='m:store',
        )],
        [InlineKeyboardButton(
            '💶 Consultar precio', callback_data='m:price_query',
        )],
        [InlineKeyboardButton('💸 Más barato', callback_data='m:price')],
    ])


#----| Construir el teclado de tickets
def _teclado_tickets() -> InlineKeyboardMarkup:
    return _teclado_volver_menu([
        [InlineKeyboardButton(
            '📋 Revisar tickets', callback_data='m:review',
        )],
        [InlineKeyboardButton(
            '🗂️ Ver tickets subidos', callback_data='m:tickets_hist',
        )],
        [InlineKeyboardButton(
            '🔄 Reintentar pendientes', callback_data='m:retry',
        )],
    ])


#----| Mostrar el menú principal
async def cmd_menu(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID
            or update.message is None):
        return
    await update.message.reply_text(
        'Menú principal:', reply_markup=_teclado_principal(),
    )


#----| Ejecutar manualmente el reintento de tickets
async def cmd_reintentar(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Ejecuta manualmente el mismo reintento que realiza el job periódico."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID
            or update.message is None):
        return
    await reintentar_pendientes_job(context)
    await update.message.reply_text('Reintento de tickets pendientes ejecutado.')


#----| Gestionar los callbacks del menú
async def manejar_callback_menu(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        await query.answer()
        return
    dato = query.data or ''
    if dato.startswith('m:busqueda:'):
        try:
            origen = await manejar_callback_busqueda(query, context, dato)
            if origen == 'estadisticas':
                await _editar(
                    query, 'Estadísticas:', _teclado_estadisticas(),
                )
            elif origen == 'comando':
                await _editar(
                    query, 'Búsqueda cancelada.', _teclado_volver_menu([]),
                )
        except Exception:
            logger.exception('Error al ejecutar un botón de búsqueda')
            await _editar(
                query,
                'No se pudo completar la búsqueda.',
                _teclado_volver_menu([]),
            )
        return
    await query.answer()
    if context.user_data is not None and dato in (
        'm:home', 'm:stats', 'm:verify', 'm:tickets',
    ):
        for clave in (
            'ticket_revision', 'tickets_revision_lista',
            'tickets_historial_lista',
            'pendientes_revision', 'medida_actual', 'sin_medida_lista',
        ):
            context.user_data.pop(clave, None)
    #Así se descartan estados de submenús anteriores al abrir otra opción.
    if context.user_data is not None:
        if dato not in ('m:price', 'm:compra'):
            context.user_data.pop('menu_precio', None)
            context.user_data.pop('menu_compra', None)
            context.user_data.pop('menu_busqueda_producto', None)
        if not dato.startswith('m:product:'):
            context.user_data.pop('menu_productos', None)
        if not dato.startswith('m:periodo:'):
            context.user_data.pop('menu_periodo', None)
    mensaje = query.message
    if mensaje is not None and not all(
        hasattr(mensaje, atributo)
        for atributo in ('chat_id', 'message_id', 'reply_text')
    ):
        mensaje = None
    try:
        if dato == 'm:home':
            await _editar(query, 'Menú principal:', _teclado_principal())
            return
        if dato == 'm:stats':
            teclado = _teclado_estadisticas()
            if (
                mensaje is not None
                and getattr(mensaje, 'text', None) == 'Menú principal:'
            ):
                await mensaje.reply_text(
                    'Estadísticas:', reply_markup=teclado,
                )
            else:
                await _editar(query, 'Estadísticas:', teclado)
            return
        if dato == 'm:verify':
            teclado = _teclado_volver_menu([
                [InlineKeyboardButton('🏷️ Alias', callback_data='m:verify:alias')],
                [InlineKeyboardButton('✏️ Editar productos', callback_data='m:products')],
                [InlineKeyboardButton('📏 Sin medida', callback_data='m:sin_medida')],
                [InlineKeyboardButton(
                    '📦 Pendientes de productos',
                    callback_data='m:verify:producto',
                )],
            ], texto_menu='‹ Menú principal')
            if (
                mensaje is not None
                and getattr(mensaje, 'text', None) == 'Menú principal:'
            ):
                await mensaje.reply_text(
                    '¿Qué quieres revisar?', reply_markup=teclado,
                )
            else:
                await _editar(query, '¿Qué quieres revisar?', teclado)
            return
        if dato == 'm:tickets':
            teclado = _teclado_tickets()
            if (
                mensaje is not None
                and getattr(mensaje, 'text', None) == 'Menú principal:'
            ):
                await mensaje.reply_text(
                    'Tickets:', reply_markup=teclado,
                )
            else:
                await _editar(query, 'Tickets:', teclado)
            return
        if dato == 'm:products':
            if context.user_data is not None and mensaje is not None:
                context.user_data.pop('pendientes_revision', None)
                context.user_data['menu_productos'] = {
                    'etapa': 'esperando',
                    'expira_en': time.time() + CADUCIDAD_MENU_SEGUNDOS,
                    'chat_id': mensaje.chat_id,
                    'message_id': mensaje.message_id,
                }
            await _editar(
                query,
                'Escribe una palabra del nombre del producto que quieres editar:',
                InlineKeyboardMarkup([[
                    InlineKeyboardButton(
                        '‹ Verificación', callback_data='m:verify',
                    ),
                ]]),
            )
            return
        if dato.startswith('m:product:'):
            await manejar_seleccion_producto_menu(query, context, dato)
            return
        if dato == 'm:sin_medida':
            await _mostrar_lista_sin_medida(query, context, 0)
            return
        if dato.startswith('m:verify:'):
            tipo = dato.split(':')[2]
            if tipo not in ('alias', 'producto'):
                await _editar(query, 'Opción no disponible.', _teclado_principal())
                return
            await abrir_pendientes(query, tipo, 0)
            return
        if dato == 'm:price':
            await _iniciar_busqueda_producto(query, context, 'barato')
            return
        if dato == 'm:classify':
            texto = await _clasificar_y_resumir()
            if mensaje is not None and getattr(
                    mensaje, 'text', None) == 'Menú principal:':
                await mensaje.reply_text(
                    texto, reply_markup=_teclado_volver_menu([]),
                )
            else:
                await _editar(query, texto, _teclado_volver_menu([]))
            return
        if dato == 'm:review':
            await mostrar_tickets_revisar(
                query, user_data=_obtener_user_data(context),
            )
            return
        if dato == 'm:tickets_hist':
            await mostrar_tickets_subidos(
                query, user_data=_obtener_user_data(context),
            )
            return
        if dato == 'm:retry':
            completado = await reintentar_pendientes_job(context)
            await _editar(
                query,
                (
                    'Solicitud de reintento ejecutada. Si había tickets '
                    'pendientes, recibirás sus resultados en mensajes '
                    'separados.'
                    if completado else
                    'No se pudo completar el reintento. Revisa los errores '
                    'registrados.'
                ),
                _teclado_tickets(),
            )
            return
        if dato == 'm:help':
            from src.bot.menu import TEXTO_AYUDA

            if mensaje is not None:
                await mensaje.reply_text(
                    TEXTO_AYUDA, reply_markup=_teclado_volver_menu([]),
                )
            return
        if dato in ('m:expense', 'm:category', 'm:store'):
            await _mostrar_periodos(query, dato)
            return
        if dato.startswith('m:periodos:'):
            _, _, prefijo = dato.split(':')
            informe = {
                'gasto': 'm:expense',
                'cat': 'm:category',
                'est': 'm:store',
            }.get(prefijo)
            if informe is None:
                await _editar(
                    query, 'Periodo no disponible.', _teclado_estadisticas(),
                )
                return
            await _mostrar_periodos(query, informe)
            return
        if dato.startswith('m:periodo:'):
            partes = dato.split(':')
            if len(partes) != 4:
                await _editar(
                    query, 'Periodo no disponible.', _teclado_estadisticas(),
                )
                return
            accion, prefijo = partes[2], partes[3]
            informes = {
                'gasto': 'm:expense',
                'cat': 'm:category',
                'est': 'm:store',
            }
            if prefijo not in informes:
                await _editar(
                    query, 'Periodo no disponible.', _teclado_estadisticas(),
                )
                return
            if accion == 'custom':
                await _iniciar_periodo_personalizado(
                    query, context, prefijo,
                )
            elif accion == 'back':
                context.user_data.pop('menu_periodo', None)
                await _mostrar_periodos(query, informes[prefijo])
            else:
                await _editar(
                    query, 'Periodo no disponible.', _teclado_estadisticas(),
                )
            return
        if dato.startswith('m:per:'):
            _, _, informe, periodo = dato.split(':')
            await _ejecutar_informe(query, informe, int(periodo))
            return
        if dato == 'm:price_query':
            if context.user_data is None or mensaje is None:
                return
            context.user_data['menu_precio'] = {
                'chat_id': mensaje.chat_id,
                'message_id': mensaje.message_id,
                'expira_en': time.time() + CADUCIDAD_MENU_SEGUNDOS,
            }
            await _editar(
                query,
                'Escribe el producto o la consulta de precio:',
                InlineKeyboardMarkup([[
                    InlineKeyboardButton(
                        '‹ Estadísticas', callback_data='m:stats',
                    ),
                ]]),
            )
            return
        if dato == 'm:compra':
            if context.user_data is not None and mensaje is not None:
                pantalla = await mensaje.reply_text(
                    'Escribe los detalles de la compra:',
                    reply_markup=InlineKeyboardMarkup([[
                        InlineKeyboardButton(
                            '‹ Menú principal', callback_data='m:home',
                        ),
                    ]]),
                )
                context.user_data['menu_compra'] = {
                    'expira_en': time.time() + CADUCIDAD_MENU_SEGUNDOS,
                    'chat_id': pantalla.chat_id,
                    'message_id': pantalla.message_id,
                }
            return
        await _editar(query, 'Opción no disponible.', _teclado_principal())
    except Exception:
        logger.exception('Error al ejecutar una acción del menú')
        await _editar(query, 'No se pudo completar la acción.', _teclado_principal())
