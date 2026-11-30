"""Punto de entrada del bot de Telegram."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import logging
#--| Terceros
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
    manejar_callback_pendientes,
    manejar_foto,
    manejar_texto_producto,
    reintentar_pendientes_job,
)
from src.bot.menu import (
    cmd_menu,
    cmd_reintentar,
    manejar_callback_menu,
    manejar_texto_menu,
)
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('bot', 'bot.log')


#----| Arrancar bot
def main() -> None:
    """Configura los manejadores e inicia la recepción de actualizaciones."""
    aplicacion: Application = (
        Application.builder().token(settings.TELEGRAM_BOT_TOKEN).build()
    )
    aplicacion.add_handler(CommandHandler('start', cmd_start))
    aplicacion.add_handler(CommandHandler('ayuda', cmd_ayuda))
    aplicacion.add_handler(CommandHandler('menu', cmd_menu))
    aplicacion.add_handler(CommandHandler('reintentar', cmd_reintentar))
    aplicacion.add_handler(CommandHandler('cancelar', cmd_cancelar))
    aplicacion.add_handler(CommandHandler('compra', cmd_compra))
    aplicacion.add_handler(CommandHandler('precio', cmd_precio))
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
