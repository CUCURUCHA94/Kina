"""Entrada de texto de las acciones iniciadas desde el menu."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
import asyncio
import time
from datetime import date
#--| Terceros
from telegram import InlineKeyboardMarkup, InlineKeyboardButton, Update
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.bot.handlers.common import CADUCIDAD_ESTADO_SEGUNDOS
from src.bot.handlers.compra import _mostrar_borrador_compra
from src.bot.handlers.precios import _consultar_precio
from src.servicios.revision import listar_productos_similares
from src.bot.menu_handlers.shared import (
    logger,
)
from src.bot.menu_handlers.shared import (
    _teclado_volver_menu,
)



#----| Procesar texto de una acción del menú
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
            from src.servicios.compra_manual import interpretar_compra, resolver_borrador

            borrador = await asyncio.to_thread(interpretar_compra, texto, date.today())
            resuelto = await asyncio.to_thread(resolver_borrador, borrador)
            estado_compra = {
                'borrador': resuelto or borrador,
                'token': str(time.time_ns()),
                'chat_id': estado['chat_id'],
                'message_id': estado['message_id'],
                'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
                'stage': 'preview',
            }
            user_data['compra_manual'] = estado_compra
            user_data.pop('menu_compra', None)
            await _mostrar_borrador_compra(context, estado_compra)
            return
        if clave_estado == 'menu_productos':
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
