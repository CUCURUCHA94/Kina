"""Punto de registro del menú inline del bot."""

__all__ = [
    'cmd_menu',
    'manejar_callback_menu',
    'manejar_texto_menu',
    'TEXTO_AYUDA',
]

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
#--| Terceros
#--| Mis imports
from src.bot.menu_handlers.acciones import (
    cmd_menu,
    manejar_callback_menu,
)
from src.bot.menu_handlers.texto import manejar_texto_menu

TEXTO_AYUDA = (
    'Usa el menú para consultar gastos y precios, gestionar productos, '
    'revisar tickets y registrar compras.\n\n'
    'Comandos disponibles\n'
    '/start - Iniciar el bot\n'
    '/ayuda - Mostrar esta ayuda\n'
    '/menu - Abrir el menú interactivo\n'
    '/cancelar - Cancelar una acción en curso\n\n'
    'Para reintentar tickets: Menú → Tickets → Reintentar pendientes.'
)
