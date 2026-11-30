"""Informes de gastos y sus comandos."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
import asyncio
from datetime import timedelta, date
from typing import Any, Optional
#--| Terceros
from telegram import Update
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.bot.formateo import (
    texto_gasto_mensual,
    texto_gasto_por_establecimiento,
    texto_gasto_por_categoria,
)
from src.servicios.analisis import (
    gasto_por_establecimiento,
    gasto_por_categoria,
    gasto_por_mes,
)
from src.bot import graficos
from src.bot.handlers.common import (
    logger,
)
from src.bot.handlers.common import (
    _limpiar_espera_nombre,
    _responder_en_trozos,
)



#----| Obtener los datos del gasto mensual
async def _datos_gasto_mensual(meses: int) -> list[dict[str, Any]]:
    return await asyncio.to_thread(gasto_por_mes, meses)


#----| Obtener los gastos por categoría
async def _datos_gastos_categoria(meses: Optional[int] = None) -> tuple[list[dict[str, Any]], str, str]:
    hoy = date.today()
    desde = hoy.replace(day=1) if meses is None else _fecha_hace_meses(hoy, meses)
    hasta_consulta = hoy + timedelta(days=1)
    filas = await asyncio.to_thread(
        gasto_por_categoria, desde.isoformat(), hasta_consulta.isoformat(),
    )
    return filas, desde.isoformat(), hoy.isoformat()


#----| Obtener los gastos por establecimiento
async def _datos_gastos_establecimiento(
        meses: Optional[int] = None) -> tuple[list[dict[str, Any]], str, str]:
    hoy = date.today()
    desde = hoy.replace(day=1) if meses is None else _fecha_hace_meses(hoy, meses)
    hasta_consulta = hoy + timedelta(days=1)
    filas = await asyncio.to_thread(
        gasto_por_establecimiento,
        desde.isoformat(), hasta_consulta.isoformat(),
    )
    return filas, desde.isoformat(), hoy.isoformat()


#----| Calcular una fecha restando meses de calendario
def _fecha_hace_meses(hoy: date, meses: int) -> date:
    """Resta meses de calendario y limita el día al último del mes destino."""
    indice = hoy.year * 12 + hoy.month - 1 - meses
    anio, mes0 = divmod(indice, 12)
    mes = mes0 + 1
    ultimo = (date(anio + (mes == 12), 1 if mes == 12 else mes + 1, 1) - timedelta(days=1)).day
    return date(anio, mes, min(hoy.day, ultimo))


#----| Consultar el gasto mensual
async def cmd_gasto(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra el gasto mensual y, si existe, su gráfico."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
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
        filas = await _datos_gasto_mensual(meses)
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


#----| Consultar gastos por categoría
async def cmd_categorias(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra los gastos por categoría desde el inicio del mes."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    args = context.args or []
    if len(args) > 1:
        await update.message.reply_text('Uso: /categorias [meses]')
        return
    try:
        meses = int(args[0]) if args else None
        if meses is not None and meses <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text('Uso: /categorias [meses]')
        return
    try:
        filas, fecha_desde, fecha_hasta = await _datos_gastos_categoria(meses)
        texto = texto_gasto_por_categoria(filas, fecha_desde, fecha_hasta)
        if not filas:
            texto += '\nPrueba con /categorias 6 para ver los últimos 6 meses.'
        await _responder_en_trozos(
            update,
            texto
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
            fecha_desde,
            fecha_hasta,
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


#----| Consultar gastos por establecimiento
async def cmd_establecimientos(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra los gastos por establecimiento desde el inicio del mes."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    args = context.args or []
    if len(args) > 1:
        await update.message.reply_text('Uso: /establecimientos [meses]')
        return
    try:
        meses = int(args[0]) if args else None
        if meses is not None and meses <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text('Uso: /establecimientos [meses]')
        return
    try:
        filas, fecha_desde, fecha_hasta = await _datos_gastos_establecimiento(meses)
        texto = texto_gasto_por_establecimiento(filas, fecha_desde, fecha_hasta)
        if not filas:
            texto += '\nPrueba con /establecimientos 6 para ver los últimos 6 meses.'
        await _responder_en_trozos(
            update,
            texto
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
            fecha_desde,
            fecha_hasta,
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
