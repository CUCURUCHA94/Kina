"""Menú inline y acciones que reutilizan los servicios del bot."""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Any
import asyncio
import logging
import time
from datetime import date
#--| Terceros
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.utils.logger import logger_personalizado

#----| Logger personalizado
# pylint: disable=unused-argument
logger: logging.Logger = logger_personalizado('bot-menu', 'menu.log')
CADUCIDAD_MENU_SEGUNDOS = 1200

TEXTO_AYUDA = (
    'Comandos disponibles\n\n'
    'Gastos\n'
    '/gasto [meses] - Gasto mensual (por defecto 6 meses)\n'
    '/precio <texto> - Consultar el precio de un producto\n\n'
    'Verificación\n'
    '/pendientes - Ver Alias o Productos pendientes\n'
    'Tickets\n'
    '/reintentar - Reintentar tickets pendientes\n\n'
    'Otros\n'
    '/start - Iniciar el bot\n'
    '/ayuda - Mostrar esta ayuda\n'
    '/menu - Abrir el menú interactivo\n'
    '/compra <texto> - Registrar una compra manual\n'
    '/cancelar - Cancelar una acción en curso'
)


## -- ## -- ## -- ## --| FUNCIONES AUXILIARES |-- ## -- ## -- ## -- ##
#----| Teclado principal del menú
def _teclado_principal() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton('📊 Estadísticas', callback_data='m:stats')],
        [InlineKeyboardButton('✅ Verificación', callback_data='m:verify')],
        [InlineKeyboardButton('🗃️ Clasificar', callback_data='m:classify')],
        [InlineKeyboardButton('📋 Revisar tickets', callback_data='m:review')],
        [InlineKeyboardButton('❓ Ayuda', callback_data='m:help')],
        [InlineKeyboardButton('🛒 Registrar compra', callback_data='m:compra')],
    ])


#----| Teclado con botón volver al menú
def _teclado_volver_menu(
        filas: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    filas.append([InlineKeyboardButton('‹ Menú', callback_data='m:home')])
    return InlineKeyboardMarkup(filas)


#----| Editar mensaje inline
async def _editar(query: Any, texto: str, teclado: InlineKeyboardMarkup) -> None:
    await query.edit_message_text(texto, reply_markup=teclado)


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


async def _ejecutar_informe(query: Any, informe: str, meses: int) -> None:
    from src.bot import handler
    mensaje = query.message if isinstance(query.message, Message) else None
    if informe == 'gasto':
        filas = await handler._datos_gasto_mensual(meses)
        texto = handler.texto_gasto_mensual(filas)
        grafico = lambda: handler.graficos.grafico_gasto_mensual(filas)
    elif informe == 'cat':
        filas, desde, hasta = await handler._datos_gastos_categoria(None if meses == 0 else meses)
        texto = handler.texto_gasto_por_categoria(filas, desde, hasta)
        grafico = lambda: handler.graficos.grafico_gasto_por_categoria(filas, desde, hasta)
    else:
        filas, desde, hasta = await handler._datos_gastos_establecimiento(None if meses == 0 else meses)
        texto = handler.texto_gasto_por_establecimiento(filas, desde, hasta)
        grafico = lambda: handler.graficos.grafico_gasto_por_establecimiento(filas, desde, hasta)
    await _editar(query, texto, _teclado_volver_menu([]))
    try:
        imagen = await asyncio.to_thread(grafico)
        if imagen and mensaje is not None:
            await mensaje.reply_photo(photo=imagen)
    except Exception:
        logger.exception('No se pudo generar el gráfico del informe')


## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Abrir menú principal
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


#----| Reintentar tickets pendientes
async def cmd_reintentar(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Ejecuta manualmente el mismo reintento que realiza el job periódico."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID
            or update.message is None):
        return
    from src.bot.handler import reintentar_pendientes_job

    await reintentar_pendientes_job(context)
    await update.message.reply_text('Reintento de tickets pendientes ejecutado.')


#----| Gestionar callbacks del menú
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
                [InlineKeyboardButton('✏️ Editar productos', callback_data='m:products')],
                [InlineKeyboardButton('Pendientes de productos', callback_data='m:verify:producto')],
                [InlineKeyboardButton('Alias', callback_data='m:verify:alias')],
                [InlineKeyboardButton('Sin medida', callback_data='m:sin_medida')],
            ]))
            return
        if dato == 'm:products':
            if context.user_data is not None and query.message is not None:
                context.user_data['menu_productos'] = {
                    'expira_en': time.time() + CADUCIDAD_MENU_SEGUNDOS,
                    'chat_id': query.message.chat.id,
                    'message_id': query.message.message_id,
                }
            await _editar(query, 'Escribe parte del nombre del producto a editar:',
                          _teclado_volver_menu([]))
            return
        if dato.startswith('m:product:'):
            id_producto = int(dato.split(':')[2])
            from src.bot.handler import _mostrar_detalle_pendiente

            await _mostrar_detalle_pendiente(
                query, context, 'producto', id_producto, 0,
            )
            return
        if dato == 'm:sin_medida':
            from src.bot.handler import _mostrar_lista_sin_medida

            await _mostrar_lista_sin_medida(query, context, 0)
            return
        if dato.startswith('m:verify:'):
            tipo = dato.split(':')[2]
            if tipo not in ('alias', 'producto'):
                await _editar(query, 'Opción no disponible.', _teclado_principal())
                return
            from src.bot.handler import abrir_pendientes

            await abrir_pendientes(query, tipo, 0)
            return
        if dato == 'm:price':
            if context.user_data is not None and query.message is not None:
                context.user_data.pop('menu_productos', None)
                context.user_data['menu_precio'] = {
                    'expira_en': time.time() + CADUCIDAD_MENU_SEGUNDOS,
                    'chat_id': query.message.chat.id,
                    'message_id': query.message.message_id,
                }
            await _editar(query, 'Escribe el nombre del producto para consultar su precio:',
                            _teclado_volver_menu([]))
            return
        if dato == 'm:classify':
            from src.bot.handler import _clasificar_y_resumir

            texto = await _clasificar_y_resumir()
            await _editar(query, texto, _teclado_volver_menu([]))
            return
        if dato == 'm:review':
            from src.bot.handler import _texto_tickets_revisar

            texto = await _texto_tickets_revisar()
            await _editar(query, texto, _teclado_volver_menu([]))
            return
        if dato == 'm:help':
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
            if context.user_data is not None and query.message is not None:
                context.user_data['menu_compra'] = {
                    'expira_en': time.time() + CADUCIDAD_MENU_SEGUNDOS,
                    'chat_id': query.message.chat.id,
                    'message_id': query.message.message_id,
                }
            await _editar(query, 'Escribe los detalles de la compra:', _teclado_volver_menu([]))
            return
        await _editar(query, 'Opción no disponible.', _teclado_principal())
    except Exception:
        logger.exception('Error al ejecutar una acción del menú')
        await _editar(query, 'No se pudo completar la acción.', _teclado_principal())


#----| Procesar texto de consulta de precio en menú
async def manejar_texto_menu(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Completa la consulta iniciada desde el menú."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID
            or update.message is None):
        return
    if context.user_data is None:
        return
    user_data = context.user_data
    clave_estado = (
        'menu_compra' if user_data.get('menu_compra')
        else 'menu_precio' if user_data.get('menu_precio')
        else 'menu_productos' if user_data.get('menu_productos') else None
    )
    estado = user_data.get(clave_estado) if clave_estado else None
    if not estado or not isinstance(estado, dict):
        return
    if float(estado.get('expira_en', 0)) <= time.time():
        user_data.pop(clave_estado, None)
        await update.message.reply_text('La consulta caducó. Abre /menu para empezar de nuevo.')
        return
    texto = (update.message.text or '').strip()
    if not texto:
        await update.message.reply_text('Escribe un texto para continuar.')
        return
    try:
        if clave_estado == 'menu_compra':
            from src.bot import handler
            from src.servicios.compra_manual import interpretar_compra, resolver_borrador

            borrador = await asyncio.to_thread(interpretar_compra, texto, date.today())
            resuelto = await asyncio.to_thread(resolver_borrador, borrador)
            estado_compra = {
                'borrador': resuelto or borrador,
                'token': str(time.time_ns()),
                'chat_id': estado['chat_id'],
                'message_id': estado['message_id'],
                'expira_en': time.time() + handler.CADUCIDAD_ESTADO_SEGUNDOS,
                'stage': 'preview',
            }
            user_data['compra_manual'] = estado_compra
            user_data.pop('menu_compra', None)
            await handler._mostrar_borrador_compra(context, estado_compra)
            return
        if clave_estado == 'menu_productos':
            from src.bot.handler import listar_productos_similares

            productos = await asyncio.to_thread(
                listar_productos_similares, texto, 5,
            )
            botones = [[InlineKeyboardButton(
                str(producto['nombre_estandar']),
                callback_data=f"m:product:{producto['id_producto']}",
            )] for producto in productos]
            botones.append([InlineKeyboardButton(
                '‹ Menú', callback_data='m:home',
            )])
            resultado = ('Selecciona un producto:' if productos
                         else 'No hay productos similares.')
            teclado = InlineKeyboardMarkup(botones)
        else:
            from src.bot.handler import _consultar_precio

            resultado = await _consultar_precio(texto)
            teclado = _teclado_volver_menu([])
        await context.bot.edit_message_text(
            chat_id=estado['chat_id'],
            message_id=estado['message_id'],
            text=resultado,
            reply_markup=teclado,
        )
        user_data.pop(clave_estado, None)
    except Exception:
        logger.exception('No se pudo consultar el precio desde el menú')
        await update.message.reply_text('No se pudo consultar el precio.')
