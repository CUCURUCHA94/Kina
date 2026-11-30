"""Teclados, edicion inline y estado comun del menu."""

import logging
from typing import Any
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from src.utils.logger import logger_personalizado



def _teclado_principal() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton('📊 Estadísticas', callback_data='m:stats')],
        [InlineKeyboardButton('✅ Verificación', callback_data='m:verify')],
        [InlineKeyboardButton('🗃️ Clasificar', callback_data='m:classify')],
        [InlineKeyboardButton('📋 Revisar tickets', callback_data='m:review')],
        [InlineKeyboardButton('❓ Ayuda', callback_data='m:help')],
        [InlineKeyboardButton('🛒 Registrar compra', callback_data='m:compra')],
    ])


def _teclado_volver_menu(
        filas: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    filas.append([InlineKeyboardButton('‹ Menú', callback_data='m:home')])
    return InlineKeyboardMarkup(filas)


async def _editar(query: Any, texto: str, teclado: InlineKeyboardMarkup) -> None:
    await query.edit_message_text(texto, reply_markup=teclado)


CADUCIDAD_MENU_SEGUNDOS = 1200
logger: logging.Logger = logger_personalizado('bot-menu', 'menu.log')
