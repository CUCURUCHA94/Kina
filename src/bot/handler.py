"""Punto de registro de comandos y callbacks del bot de Telegram."""

from config.settings import settings
from src.bot import graficos
from src.bot.menu import TEXTO_AYUDA
from src.bot.formateo import (
    texto_gasto_mensual,
    texto_gasto_por_categoria,
    texto_gasto_por_establecimiento,
)
from src.servicios.revision import listar_productos_similares
from src.bot.handlers.common import (
    CADUCIDAD_ESTADO_SEGUNDOS,
    logger,
)
from src.bot.handlers.compra import (
    _manejar_callback_compra,
    _manejar_callback_formato,
    _manejar_callback_medida,
    _manejar_callback_sin_medida,
    _mostrar_borrador_compra,
    cmd_ayuda,
    cmd_compra,
    cmd_start,
)
from src.bot.handlers.precios import _consultar_precio, cmd_precio
from src.bot.handlers.estadisticas import (
    _datos_gasto_mensual,
    _datos_gastos_categoria,
    _datos_gastos_establecimiento,
    cmd_categorias,
    cmd_establecimientos,
    cmd_gasto,
)
from src.bot.handlers.tickets import (
    cmd_cancelar,
    cmd_clasificar,
    cmd_revisar,
    manejar_foto,
    reintentar_pendientes_job,
    _clasificar_y_resumir,
    _texto_tickets_revisar,
)
from src.bot.handlers.pendientes_listas import (
    _mostrar_detalle_pendiente,
    _mostrar_lista_pendientes,
    _mostrar_lista_sin_medida,
    abrir_pendientes,
    cmd_pendientes,
    cmd_verificado,
)
from src.bot.handlers.pendientes_callbacks import manejar_callback_pendientes
from src.bot.handlers.pendientes_texto import manejar_texto_producto
