"""Teclados, edicion inline y estado comun del menu."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
import logging
from typing import Any
#--| Terceros
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
#--| Mis imports
from src.utils.logger import logger_personalizado



#----| Construir el teclado principal
def _teclado_principal() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton('📊 Estadísticas', callback_data='m:stats')],
        [InlineKeyboardButton('✅ Verificación', callback_data='m:verify')],
        [InlineKeyboardButton('🗃️ Clasificar', callback_data='m:classify')],
        [InlineKeyboardButton('📋 Revisar tickets', callback_data='m:review')],
        [InlineKeyboardButton('🛒 Registrar compra', callback_data='m:compra')],
        [InlineKeyboardButton('❓ Ayuda', callback_data='m:help')],
    ])


#----| Añadir la opción de volver al menú
def _teclado_volver_menu(
        filas: list[list[InlineKeyboardButton]],
        texto_menu: str = '‹ Menú') -> InlineKeyboardMarkup:
    filas.append([InlineKeyboardButton(texto_menu, callback_data='m:home')])
    return InlineKeyboardMarkup(filas)


#----| Editar el mensaje de un callback
async def _editar(query: Any, texto: str, teclado: InlineKeyboardMarkup) -> None:
    await query.edit_message_text(texto, reply_markup=teclado)


CADUCIDAD_MENU_SEGUNDOS = 1200
logger: logging.Logger = logger_personalizado('bot-menu', 'menu.log')
