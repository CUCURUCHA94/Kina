"""Consulta de precios desde comandos."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
import asyncio
#--| Terceros
from telegram import Update
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.servicios.precios import responder_consulta
from src.bot.handlers.common import (
    logger,
)



#----| Consultar un precio desde un comando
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


#----| Ejecutar la consulta de precio en un hilo
async def _consultar_precio(texto: str) -> str:
    """Obtiene la respuesta que comparten /precio y el menú."""
    return await asyncio.to_thread(responder_consulta, texto)
