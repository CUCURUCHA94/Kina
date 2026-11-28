"""Manejadores asíncronos de comandos y mensajes del bot de Telegram."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import asyncio
import base64
import logging
from datetime import date, timedelta
from typing import Any
#--| Terceros
from telegram import Update
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.bot.formateo import (
    lista_pendientes_verificacion,
    lista_tickets_revisar,
    resumen_clasificacion,
    resumen_ticket,
    texto_gasto_mensual,
    texto_gasto_por_categoria,
    texto_gasto_por_establecimiento,
)
from src.database.transacciones import listar_transacciones_revisar
from src.servicios.analisis import (
    gasto_por_categoria,
    gasto_por_establecimiento,
    gasto_por_mes,
)
from src.servicios.pendientes import clasificar_pendientes
from src.servicios.revision import (
    listar_pendientes_verificacion,
    marcar_verificado,
)
from src.servicios.tickets import procesar_ticket
from src.utils.logger import logger_personalizado
from src.bot import graficos

#----| Logger personalizado
# pylint: disable=unused-argument
logger: logging.Logger = logger_personalizado('bot-handler', 'handler.log')

## -- ## -- ## -- ## --| FUNCIONES AUXILIARES|-- ## -- ## -- ## -- ##
#----| Responder en trozos para evitar límite de Telegram
async def _responder_en_trozos(
        update: Update,
        texto: str,
        limite: int = 4000) -> None:
    """Envía un texto largo en varios mensajes sin cortar líneas.

    Args:
        update: Objeto Update de Telegram.
        texto: Texto completo a enviar.
        limite: Longitud máxima de cada trozo (por defecto 4000).
    """
    if not texto or update.message is None:
        return
    mensaje = update.message
    lineas: list[str] = texto.splitlines(keepends=True)
    trozo_actual: list[str] = []
    longitud_actual: int = 0

    for linea in lineas:
        if longitud_actual + len(linea) > limite and trozo_actual:
            await mensaje.reply_text(''.join(trozo_actual))
            trozo_actual = []
            longitud_actual = 0
        trozo_actual.append(linea)
        longitud_actual += len(linea)

    if trozo_actual:
        await mensaje.reply_text(''.join(trozo_actual))

## -- ## -- ## -- ## --| FUNCIONES|-- ## -- ## -- ## -- ##
#----| Iniciar bot
async def cmd_start(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Envía un saludo y la lista de comandos disponibles."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    await update.message.reply_text(
        'Bot de gastos listo. Comandos disponibles:\n'
        '/start - Iniciar el bot\n'
        '/ayuda - Mostrar esta ayuda\n'
        '/clasificar - Clasificar líneas pendientes\n'
        '/revisar - Ver tickets por revisar\n'
        '/pendientes - Ver elementos por verificar\n'
        '/verificado <alias|producto> <id> - Marcar un elemento verificado\n'
        '/gasto [meses] - Consultar gastos mensuales (por defecto 6)\n'
        '/categorias - Gastos por categoría del mes actual\n'
        '/establecimientos - Gastos por establecimiento del mes actual'
    )


#----| Mostrar ayuda
async def cmd_ayuda(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra la lista de comandos disponibles."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    await update.message.reply_text(
        'Comandos disponibles:\n'
        '/start - Iniciar el bot\n'
        '/ayuda - Mostrar esta ayuda\n'
        '/clasificar - Clasificar líneas pendientes\n'
        '/revisar - Ver tickets por revisar\n'
        '/pendientes - Ver elementos por verificar\n'
        '/verificado <alias|producto> <id> - Marcar un elemento verificado\n'
        '/gasto [meses] - Consultar gastos mensuales (por defecto 6)\n'
        '/categorias - Gastos por categoría del mes actual\n'
        '/establecimientos - Gastos por establecimiento del mes actual'
    )


#----| Procesar foto de ticket
async def manejar_foto(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Descarga una foto y procesa el ticket sin bloquear el bucle."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None or not update.message.photo:
        return
    try:
        archivo = await update.message.photo[-1].get_file()
        contenido = await archivo.download_as_bytearray()
        imagen_base64: str = base64.b64encode(contenido).decode('ascii')
        resultado = await asyncio.to_thread(procesar_ticket, imagen_base64)
        await update.message.reply_text(resumen_ticket(resultado))
    except Exception:
        logger.exception('[BOT] Error al procesar la foto del ticket')
        await update.message.reply_text(
            'No se pudo procesar la foto. Inténtalo de nuevo más tarde.'
        )


#----| Clasificar pendientes
async def cmd_clasificar(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Clasifica las líneas de ticket pendientes."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    try:
        resultado = await asyncio.to_thread(clasificar_pendientes)
        await update.message.reply_text(resumen_clasificacion(resultado))
    except Exception:
        logger.exception('[BOT] Error al clasificar pendientes')
        await update.message.reply_text('No se pudieron clasificar los pendientes.')


#----| Listar tickets por revisar
async def cmd_revisar(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra los tickets marcados para revisión manual."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    try:
        filas = await asyncio.to_thread(listar_transacciones_revisar)
        await _responder_en_trozos(update, lista_tickets_revisar(filas))
    except Exception:
        logger.exception('[BOT] Error al listar tickets por revisar')
        await update.message.reply_text('No se pudieron consultar los tickets.')


#----| Listar pendientes de verificación
async def cmd_pendientes(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra los alias y productos pendientes de verificación."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    try:
        filas = await asyncio.to_thread(listar_pendientes_verificacion)
        await _responder_en_trozos(update, lista_pendientes_verificacion(filas))
    except Exception:
        logger.exception('[BOT] Error al listar pendientes de verificación')
        await update.message.reply_text(
            'No se pudieron consultar los pendientes de verificación.'
        )


#----| Marcar elemento como verificado
async def cmd_verificado(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Marca un alias o producto como verificado."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    mensaje_uso: str = 'Uso: /verificado alias 123 o /verificado producto 45'
    args = context.args or []
    if len(args) != 2 or args[0] not in ('alias', 'producto'):
        await update.message.reply_text(mensaje_uso)
        return
    try:
        id_item: int = int(args[1])
        if id_item <= 0:
            raise ValueError('El identificador debe ser positivo')
    except ValueError:
        await update.message.reply_text(mensaje_uso)
        return
    try:
        verificado: bool = await asyncio.to_thread(
            marcar_verificado, args[0], id_item,
        )
        if verificado:
            await update.message.reply_text(
                f'{args[0].capitalize()} {id_item} marcado como verificado.'
            )
        else:
            await update.message.reply_text(
                f'No se encontró {args[0]} {id_item}.'
            )
    except Exception:
        logger.exception('[BOT] Error al marcar elemento como verificado')
        await update.message.reply_text(
            'No se pudo marcar el elemento como verificado.'
        )


#----| Consultar gasto mensual
async def cmd_gasto(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra el gasto mensual y, si existe, su gráfico."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    args = context.args or []
    if len(args) > 1:
        await update.message.reply_text('Uso: /gasto [meses]')
        return
    try:
        meses: int = int(args[0]) if args else 6
        if meses <= 0:
            raise ValueError('El número de meses debe ser positivo')
    except ValueError:
        await update.message.reply_text('Uso: /gasto [meses]')
        return
    try:
        filas = await asyncio.to_thread(gasto_por_mes, meses)
        await _responder_en_trozos(update, texto_gasto_mensual(filas))
    except Exception:
        logger.exception('[BOT] Error al consultar el gasto mensual')
        await update.message.reply_text('No se pudo consultar el gasto mensual.')
        return
    try:
        imagen: Any = await asyncio.to_thread(
            graficos.grafico_gasto_mensual, filas,
        )
        if imagen:
            await update.message.reply_photo(photo=imagen)
    except ModuleNotFoundError as error:
        if error.name != 'src.bot.graficos':
            logger.exception('[BOT] No se pudo cargar el gráfico mensual')
        else:
            logger.warning('[BOT] Módulo de gráficos no disponible')
    except Exception:
        logger.exception('[BOT] Error al generar o enviar el gráfico mensual')


#----| Consultar gasto por categoría
async def cmd_categorias(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra los gastos por categoría desde el inicio del mes."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    hoy: date = date.today()
    fecha_desde: date = hoy.replace(day=1)
    fecha_hasta_consulta: date = hoy + timedelta(days=1)
    try:
        filas = await asyncio.to_thread(
            gasto_por_categoria,
            fecha_desde.isoformat(),
            fecha_hasta_consulta.isoformat(),
        )
        await _responder_en_trozos(
            update,
            texto_gasto_por_categoria(
                filas, fecha_desde.isoformat(), hoy.isoformat(),
            )
        )
    except Exception:
        logger.exception('[BOT] Error al consultar gastos por categoría')
        await update.message.reply_text(
            'No se pudieron consultar los gastos por categoría.'
        )
        return
    try:
        imagen: Any = await asyncio.to_thread(
                graficos.grafico_gasto_por_categoria,
                filas,
                fecha_desde.isoformat(),
                hoy.isoformat(),
            )
        if imagen:
            await update.message.reply_photo(photo=imagen)
    except ModuleNotFoundError as error:
        if error.name != 'src.bot.graficos':
            logger.exception('[BOT] No se pudo cargar el gráfico por categoría')
        else:
            logger.warning('[BOT] Módulo de gráficos no disponible')
    except Exception:
        logger.exception('[BOT] Error al generar o enviar el gráfico por categoría')


#----| Consultar gasto por establecimiento
async def cmd_establecimientos(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra los gastos por establecimiento desde el inicio del mes."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    hoy: date = date.today()
    fecha_desde: date = hoy.replace(day=1)
    fecha_hasta_consulta: date = hoy + timedelta(days=1)
    try:
        filas = await asyncio.to_thread(
            gasto_por_establecimiento,
            fecha_desde.isoformat(),
            fecha_hasta_consulta.isoformat(),
        )
        await _responder_en_trozos(
            update,
            texto_gasto_por_establecimiento(
                filas, fecha_desde.isoformat(), hoy.isoformat(),
            )
        )
    except Exception:
        logger.exception('[BOT] Error al consultar gastos por establecimiento')
        await update.message.reply_text(
            'No se pudieron consultar los gastos por establecimiento.'
        )
        return
    try:
        imagen: Any = await asyncio.to_thread(
            graficos.grafico_gasto_por_establecimiento,
            filas,
            fecha_desde.isoformat(),
            hoy.isoformat(),
        )
        if imagen:
            await update.message.reply_photo(photo=imagen)
    except ModuleNotFoundError as error:
        if error.name != 'src.bot.graficos':
            logger.exception(
                '[BOT] No se pudo cargar el gráfico por establecimiento',
            )
        else:
            logger.warning('[BOT] Módulo de gráficos no disponible')
    except Exception:
        logger.exception(
            '[BOT] Error al generar o enviar el gráfico por establecimiento',
        )
