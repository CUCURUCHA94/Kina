"""Recepcion, clasificacion y reintento de tickets."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
import asyncio
import re
from datetime import datetime
from typing import Any
#--| Terceros
from telegram import Update
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.bot.formateo import (
    resumen_ticket,
    resumen_clasificacion,
    lista_tickets_revisar,
)
from src.database.conexdb import gestionar_conexion
from src.database.transacciones import listar_transacciones_revisar
from src.database.tickets_pendientes import (
    crear_pendiente,
    marcar_procesado,
    obtener_pendiente,
)
from src.servicios.pendientes import clasificar_pendientes
from src.servicios.tickets_pendientes import procesar_pendiente, reintentar_pendientes
from src.bot.handlers.common import (
    _lock_clasificar,
    _tickets_aviso_agotado,
    logger,
)
from src.bot.handlers.common import (
    _crear_descargador,
    _limpiar_espera_nombre,
    _obtener_user_data,
    _responder_en_trozos,
)
from src.bot.handlers.compra import (
    _preguntar_medidas,
)



#----| Clasificar pendientes y preparar el resumen
async def _clasificar_y_resumir() -> str:
    resultado = await asyncio.to_thread(clasificar_pendientes)
    return resumen_clasificacion(resultado)


#----| Clasificar pendientes después de procesar un ticket
async def _clasificar_tras_ticket(bot: Any, chat_id: int) -> None:
    """Clasifica pendientes tras guardar un ticket sin bloquear otros intentos."""
    # Evita que una foto nueva lance otra clasificación mientras una sigue activa.
    if _lock_clasificar.locked():
        return
    try:
        async with _lock_clasificar:
            resultado = await asyncio.to_thread(clasificar_pendientes)
        if resultado.get('grupos_procesados', 0) > 0 or resultado.get('lineas_asignadas', 0) > 0:
            await bot.send_message(chat_id=chat_id, text=resumen_clasificacion(resultado))
    except Exception:
        logger.exception('[BOT] Error al clasificar después de procesar ticket')


#----| Obtener el texto de los tickets por revisar
async def _texto_tickets_revisar() -> str:
    filas = await asyncio.to_thread(listar_transacciones_revisar)
    return lista_tickets_revisar(filas)


#----| Contar las líneas y alias de un producto
def _conteos_producto(id_producto: int) -> dict[str, int]:
    """Cuenta líneas y alias del producto antes de una fusión."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SELECT COUNT(*) FROM kina.lineas_ticket WHERE id_producto = %s;', (id_producto,))
            resultado_lineas = cursor.fetchone()
            if resultado_lineas is None:
                raise LookupError('No se pudo contar las líneas del producto')
            lineas = int(resultado_lineas[0])
            cursor.execute('SELECT COUNT(*) FROM kina.alias_productos WHERE id_producto = %s;', (id_producto,))
            resultado_alias = cursor.fetchone()
            if resultado_alias is None:
                raise LookupError('No se pudo contar los alias del producto')
            alias = int(resultado_alias[0])
            return {'lineas': lineas, 'alias': alias}


#----| Procesar una fotografía de ticket
async def manejar_foto(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Guarda la foto pendiente antes de descargar y procesar el ticket."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None or not update.message.photo:
        return
    mensaje = update.message
    fecha_forzada = None
    coincidencia = re.search(
        r'\bfecha\s+(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})\b',
        mensaje.caption or '',
        flags=re.IGNORECASE,
    )
    if coincidencia:
        valor_fecha = coincidencia.group(1)
        try:
            fecha_forzada = datetime.strptime(
                valor_fecha,
                '%Y-%m-%d' if '-' in valor_fecha else '%d/%m/%Y',
            ).date()
        except ValueError:
            await mensaje.reply_text(
                'La fecha indicada no es válida. Usa AAAA-MM-DD o DD/MM/AAAA.'
            )
            return
    try:
        id_pendiente = await asyncio.to_thread(
            crear_pendiente,
            mensaje.photo[-1].file_id,
            mensaje.chat_id,
            mensaje.message_id,
            fecha_forzada,
        )
    except Exception:
        logger.exception('[BOT] No se pudo guardar la foto como pendiente')
        await mensaje.reply_text(
            'No se pudo guardar la foto pendiente. Inténtalo de nuevo.'
        )
        return
    try:
        descargar = _crear_descargador(
            context.bot, asyncio.get_running_loop(),
        )
        resultado = await asyncio.to_thread(
            procesar_pendiente, id_pendiente, descargar,
        )
        if resultado.get('duplicado') is True:
            await asyncio.to_thread(
                marcar_procesado,
                id_pendiente,
                resultado.get('id_transaccion'),
            )
    except Exception:
        logger.exception('[BOT] Error al procesar la foto pendiente')
        await update.message.reply_text(
            'Guardado, lo reintento cuando vuelva la conexión'
        )
        return
    await mensaje.reply_text(resumen_ticket(resultado))
    if resultado.get('duplicado') is not True:
        await _clasificar_tras_ticket(context.bot, mensaje.chat_id)
        try:
            await _preguntar_medidas(
                context.bot,
                mensaje.chat_id,
                resultado.get('id_transaccion'),
                context,
            )
        except Exception:
            logger.exception(
                '[BOT] No se pudieron mostrar las líneas sin medida',
            )


#----| Reintentar tickets pendientes y notificar el resultado
async def reintentar_pendientes_job(
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Reintenta los tickets guardados y comunica el resultado a cada chat."""
    try:
        descargar = _crear_descargador(
            context.bot, asyncio.get_running_loop(),
        )
        resultados = await asyncio.to_thread(
            reintentar_pendientes, descargar,
        )
    except Exception:
        logger.exception('[BOT] Falló el job de reintento de tickets')
        return
    for item in resultados:
        try:
            pendiente = await asyncio.to_thread(
                obtener_pendiente, int(item['id_pendiente']),
            )
            if pendiente is None:
                logger.error(
                    '[BOT] No existe el pendiente %s devuelto por el reintento',
                    item['id_pendiente'],
                )
                continue
            chat_id = int(pendiente['chat_id'])
            if 'error' in item:
                intentos = int(item.get('intentos', 0))
                if intentos >= 12:
                    if int(item['id_pendiente']) not in _tickets_aviso_agotado:
                        await context.bot.send_message(chat_id=chat_id, text=(
                            f"El ticket pendiente #{item['id_pendiente']} no se pudo procesar tras 12 intentos. "
                            'Ya no se reintentará: reenvía la foto si quieres probar de nuevo.'
                        ))
                        _tickets_aviso_agotado.add(int(item['id_pendiente']))
                elif intentos == 1:
                    await context.bot.send_message(chat_id=chat_id, text=(
                        'No se pudo procesar el ticket pendiente. Se volverá a intentar'
                    ))
                continue
            resultado = item['resultado']
            if resultado.get('duplicado') is True:
                await asyncio.to_thread(
                    marcar_procesado,
                    int(item['id_pendiente']),
                    resultado.get('id_transaccion'),
                )
            await context.bot.send_message(
                chat_id=chat_id,
                text=resumen_ticket(resultado),
            )
            if resultado.get('duplicado') is not True:
                await _clasificar_tras_ticket(context.bot, chat_id)
                await _preguntar_medidas(
                    context.bot,
                    chat_id,
                    resultado.get('id_transaccion'),
                    context,
                )
        except Exception:
            logger.exception(
                '[BOT] No se pudo notificar el resultado del pendiente %s',
                item.get('id_pendiente'),
            )


#----| Cancelar el estado interactivo actual
async def cmd_cancelar(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Limpia el estado de revisión pendiente, compra manual, medida y formato."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    user_data = _obtener_user_data(context)
    user_data.pop('pendientes_revision', None)
    user_data.pop('compra_manual', None)
    medida_cancelada = user_data.pop('medida_actual', None) is not None
    await update.message.reply_text(
        'Entrada cancelada. Puedes retomarla en /pendientes → Sin medida, '
        'sin reenviar el ticket.'
        if medida_cancelada else 'Cancelado'
    )


#----| Clasificar las líneas pendientes
async def cmd_clasificar(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Clasifica las líneas de ticket pendientes."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    try:
        await update.message.reply_text(await _clasificar_y_resumir())
    except Exception:
        logger.exception('[BOT] Error al clasificar pendientes')
        await update.message.reply_text('No se pudieron clasificar los pendientes.')


#----| Consultar los tickets que requieren revisión
async def cmd_revisar(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra los tickets marcados para revisión manual."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    try:
        await _responder_en_trozos(update, await _texto_tickets_revisar())
    except Exception:
        logger.exception('[BOT] Error al listar tickets por revisar')
        await update.message.reply_text('No se pudieron consultar los tickets.')
