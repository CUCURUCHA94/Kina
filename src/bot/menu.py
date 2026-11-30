"""Men? inline y registro de sus manejadores."""

from config.settings import settings
from src.bot.menu_handlers.shared import (
    CADUCIDAD_MENU_SEGUNDOS,
    logger,
)
from src.bot.menu_handlers.shared import _editar, _teclado_principal, _teclado_volver_menu
from src.bot.menu_handlers.estadisticas import _ejecutar_informe, _mostrar_periodos
from src.bot.menu_handlers.acciones import cmd_menu, cmd_reintentar, manejar_callback_menu
from src.bot.menu_handlers.texto import manejar_texto_menu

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
