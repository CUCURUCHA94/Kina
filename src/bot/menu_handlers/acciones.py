"""Comandos y navegacion de los submenus."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
import time
#--| Terceros
from telegram import Message, InlineKeyboardButton, Update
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
from src.bot.menu_handlers.estadisticas import (
    _ejecutar_informe,
    _mostrar_periodos,
)
from src.bot.handlers.pendientes_listas import (
    _mostrar_detalle_pendiente,
    _mostrar_lista_sin_medida,
    abrir_pendientes,
)
from src.bot.handlers.tickets import (
    _clasificar_y_resumir,
    _texto_tickets_revisar,
    reintentar_pendientes_job,
)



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
    await query.answer()
    dato = query.data or ''
    #Así se descartan estados de submenús anteriores al abrir otra opción.
    if context.user_data is not None and dato not in ('m:price', 'm:compra'):
        context.user_data.pop('menu_precio', None)
        context.user_data.pop('menu_productos', None)
        context.user_data.pop('menu_compra', None)
    mensaje = query.message if isinstance(query.message, Message) else None
    try:
        if dato == 'm:home':
            await _editar(query, 'Menú principal:', _teclado_principal())
            return
        if dato == 'm:stats':
            await _editar(query, 'Estadísticas:', _teclado_volver_menu([
                [InlineKeyboardButton('Gasto mensual', callback_data='m:expense')],
                [InlineKeyboardButton('Por categoría', callback_data='m:category')],
                [InlineKeyboardButton('Por establecimiento', callback_data='m:store')],
                [InlineKeyboardButton('Precio de un producto', callback_data='m:price')],
            ]))
            return
        if dato == 'm:verify':
            await _editar(query, '¿Qué pendientes quieres revisar?', _teclado_volver_menu([
                [InlineKeyboardButton('🏷️ Alias', callback_data='m:verify:alias')],
                [InlineKeyboardButton('✏️ Editar productos', callback_data='m:products')],
                [InlineKeyboardButton('📏 Sin medida', callback_data='m:sin_medida')],
                [InlineKeyboardButton(
                    '📦 Pendientes de productos',
                    callback_data='m:verify:producto',
                )],
            ], texto_menu='🏠 Menú'))
            return
        if dato == 'm:products':
            if context.user_data is not None and mensaje is not None:
                context.user_data['menu_productos'] = {
                    'expira_en': time.time() + CADUCIDAD_MENU_SEGUNDOS,
                    'chat_id': mensaje.chat_id,
                    'message_id': mensaje.message_id,
                }
            await _editar(query, 'Escribe parte del nombre del producto a editar:',
                          _teclado_volver_menu([]))
            return
        if dato.startswith('m:product:'):
            id_producto = int(dato.split(':')[2])
            await _mostrar_detalle_pendiente(
                query, context, 'producto', id_producto, 0,
            )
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
            if context.user_data is not None and mensaje is not None:
                context.user_data.pop('menu_productos', None)
                context.user_data['menu_precio'] = {
                    'expira_en': time.time() + CADUCIDAD_MENU_SEGUNDOS,
                    'chat_id': mensaje.chat_id,
                    'message_id': mensaje.message_id,
                }
            await _editar(query, 'Escribe el nombre del producto para consultar su precio:',
                            _teclado_volver_menu([]))
            return
        if dato == 'm:classify':
            texto = await _clasificar_y_resumir()
            await _editar(query, texto, _teclado_volver_menu([]))
            return
        if dato == 'm:review':
            texto = await _texto_tickets_revisar()
            await _editar(query, texto, _teclado_volver_menu([]))
            return
        if dato == 'm:help':
            from src.bot.menu import TEXTO_AYUDA

            await _editar(query, TEXTO_AYUDA, _teclado_volver_menu([]))
            return
        if dato in ('m:expense', 'm:category', 'm:store'):
            await _mostrar_periodos(query, dato)
            return
        if dato.startswith('m:per:'):
            _, _, informe, periodo = dato.split(':')
            await _ejecutar_informe(query, informe, int(periodo))
            return
        if dato == 'm:compra':
            if context.user_data is not None and mensaje is not None:
                context.user_data['menu_compra'] = {
                    'expira_en': time.time() + CADUCIDAD_MENU_SEGUNDOS,
                    'chat_id': mensaje.chat_id,
                    'message_id': mensaje.message_id,
                }
            await _editar(query, 'Escribe los detalles de la compra:', _teclado_volver_menu([]))
            return
        await _editar(query, 'Opción no disponible.', _teclado_principal())
    except Exception:
        logger.exception('Error al ejecutar una acción del menú')
        await _editar(query, 'No se pudo completar la acción.', _teclado_principal())
