"""Punto de registro del menú inline del bot."""

__all__ = [
    'cmd_menu',
    'cmd_reintentar',
    'cmd_buscar_producto',
    'manejar_callback_menu',
    'manejar_texto_menu',
    'TEXTO_AYUDA',
]

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
#--| Terceros
#--| Mis imports
from src.bot.menu_handlers.acciones import (
    cmd_buscar_producto,
    cmd_menu,
    cmd_reintentar,
    manejar_callback_menu,
)
from src.bot.menu_handlers.texto import manejar_texto_menu

TEXTO_AYUDA = (
    'Comandos disponibles\n\n'
    'Gastos\n'
    '/gasto [meses] - Gasto mensual (por defecto 6 meses)\n'
    '/precio <texto> - Consultar el precio de un producto\n\n'
    '/buscar_producto [texto] - Buscar un producto del catálogo\n\n'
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
