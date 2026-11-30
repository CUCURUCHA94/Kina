"""Consulta de precios desde comandos."""

import asyncio
from telegram import Update
from telegram.ext import ContextTypes
from config.settings import settings
from src.servicios.precios import responder_consulta
from src.bot.handlers.common import (
    logger,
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
