"""Punto de entrada del bot de Telegram."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import logging
from typing import Any
#--| Terceros
from telegram import BotCommand
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    MessageHandler,
    filters,
)
#--| Mis imports
from config.settings import settings
from src.bot.handler import (
    cmd_ayuda,
    cmd_cancelar,
    cmd_categorias,
    cmd_clasificar,
    cmd_compra,
    cmd_establecimientos,
    cmd_gasto,
    cmd_pendientes,
    cmd_precio,
    cmd_revisar,
    cmd_start,
    cmd_verificado,
    manejar_callback_revision_ticket,
    manejar_foto,
    reintentar_pendientes_job,
)
from src.bot.handlers.pendientes_callbacks import manejar_callback_pendientes
from src.bot.handlers.pendientes_texto import manejar_texto_producto
from src.bot.menu import (
    cmd_buscar_producto,
    cmd_menu,
    cmd_reintentar,
    manejar_callback_menu,
    manejar_texto_menu,
)
from src.database.tickets_pendientes import recuperar_procesando
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('bot', 'bot.log')


async def manejar_error(
        update: Any,
        context: Any) -> None:
    """Registra errores no controlados y avisa al usuario autorizado."""
    try:
        logger.exception(
            '[BOT] Error no controlado al procesar una actualización',
            exc_info=context.error,
        )
    except Exception:
        return

    try:
        if update is None:
            return
        usuario = update.effective_user
        chat = update.effective_chat
        if (
                usuario is None
                or usuario.id != settings.TELEGRAM_USER_ID
                or chat is None):
            return
        await context.bot.send_message(
            chat_id=chat.id,
            text='Ha ocurrido un error, ya está anotado',
        )
    except Exception:
        try:
            logger.exception('[BOT] No se pudo enviar el aviso de error')
        except Exception:
            return


async def post_init(aplicacion: Application) -> None:
    """Publica en Telegram los comandos visibles para el usuario."""
    await aplicacion.bot.set_my_commands([
        BotCommand('gasto', 'Gasto mensual (por defecto 6 meses)'),
        BotCommand('precio', 'Consultar el precio de un producto'),
        BotCommand('buscar_producto', 'Buscar un producto del catálogo'),
        BotCommand('pendientes', 'Ver Alias o Productos pendientes'),
        BotCommand('compra', 'Registrar una compra manual'),
        BotCommand('reintentar', 'Reintentar tickets pendientes'),
        BotCommand('cancelar', 'Cancelar una acción en curso'),
        BotCommand('start', 'Iniciar el bot'),
        BotCommand('ayuda', 'Mostrar esta ayuda'),
        BotCommand('menu', 'Abrir el menú interactivo'),
    ])


#----| Arrancar bot
def main() -> None:
    """Configura los manejadores e inicia la recepción de actualizaciones."""
    aplicacion: Application = (
        Application.builder()
        .token(settings.TELEGRAM_BOT_TOKEN)
        .post_init(post_init)
        .build()
    )
    aplicacion.add_error_handler(manejar_error)
    aplicacion.add_handler(CommandHandler('start', cmd_start))
    aplicacion.add_handler(CommandHandler('ayuda', cmd_ayuda))
    aplicacion.add_handler(CommandHandler('menu', cmd_menu))
    aplicacion.add_handler(CommandHandler('reintentar', cmd_reintentar))
    aplicacion.add_handler(CommandHandler('cancelar', cmd_cancelar))
    aplicacion.add_handler(CommandHandler('compra', cmd_compra))
    aplicacion.add_handler(CommandHandler('precio', cmd_precio))
    aplicacion.add_handler(
        CommandHandler('buscar_producto', cmd_buscar_producto),
    )
    aplicacion.add_handler(CommandHandler('clasificar', cmd_clasificar))
    aplicacion.add_handler(CommandHandler('revisar', cmd_revisar))
    aplicacion.add_handler(CommandHandler('pendientes', cmd_pendientes))
    aplicacion.add_handler(CommandHandler('verificado', cmd_verificado))
    aplicacion.add_handler(CommandHandler('gasto', cmd_gasto))
    aplicacion.add_handler(CommandHandler('categorias', cmd_categorias))
    aplicacion.add_handler(
        CommandHandler('establecimientos', cmd_establecimientos),
    )
    aplicacion.add_handler(
        MessageHandler(filters.PHOTO & ~filters.COMMAND, manejar_foto),
    )
    aplicacion.add_handler(
        CallbackQueryHandler(
            manejar_callback_revision_ticket, pattern=r'^rt:',
        ),
    )
    aplicacion.add_handler(
        CallbackQueryHandler(manejar_callback_menu, pattern=r'^m:'),
    )
    aplicacion.add_handler(
        CallbackQueryHandler(manejar_callback_pendientes),
    )
    aplicacion.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            manejar_texto_producto,
        ),
    )
    aplicacion.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            manejar_texto_menu,
        ),
        group=1,
    )
    if aplicacion.job_queue is None:
        raise RuntimeError(
            'JobQueue no disponible; instala python-telegram-bot[job-queue].'
        )
    recuperados = recuperar_procesando()
    if recuperados:
        logger.info(
            '[BOT] --> tickets recuperados a pendiente: %s',
            recuperados,
        )
    aplicacion.job_queue.run_repeating(
        reintentar_pendientes_job,
        interval=300,
        first=300,
        name='reintentar_tickets_pendientes',
        user_id=settings.TELEGRAM_USER_ID,
    )
    logger.info('[BOT] Iniciando polling de Telegram')
    aplicacion.run_polling()


if __name__ == '__main__':
    main()
