"""Utilidades compartidas para los flujos del bot."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
import asyncio
import logging
import time
from typing import Any, Callable, Optional
#--| Terceros
from telegram import InlineKeyboardMarkup, Update
from telegram.error import BadRequest
from telegram.ext import ContextTypes
#--| Mis imports
from src.utils.logger import logger_personalizado



#----| Obtener los datos del usuario
def _obtener_user_data(context: ContextTypes.DEFAULT_TYPE) -> dict[str, Any]:
    """Obtiene el diccionario user_data del contexto garantizando que no sea None."""
    if context.user_data is None:
        return {}
    return context.user_data


#----| Responder en varios mensajes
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


#----| Editar un mensaje evitando errores por contenido idéntico
async def _editar_mensaje_seguro(
        destino: Any,
        texto: str,
        reply_markup: Optional[InlineKeyboardMarkup] = None,
        **kwargs: Any) -> None:
    """Edita un mensaje ignorando el error 'Message is not modified'."""
    try:
        if kwargs:
            await destino.edit_message_text(
                text=texto,
                reply_markup=reply_markup,
                **kwargs,
            )
        else:
            await destino.edit_message_text(
                texto,
                reply_markup=reply_markup,
            )
    except BadRequest as error:
        if 'Message is not modified' in str(error):
            return
        raise


#----| Limpiar el estado de espera de nombre
def _limpiar_espera_nombre(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Limpia el estado de revisión si esperaba el nombre de un producto."""
    user_data = _obtener_user_data(context)
    estado: dict[str, Any] = user_data.get('pendientes_revision', {})
    if estado.get('stage') == 'await_product_name':
        user_data.pop('pendientes_revision', None)


#----| Comprobar si un estado ha caducado
def _estado_caducado(estado: dict[str, Any]) -> bool:
    """Indica si un flujo interactivo ha superado su tiempo de vida."""
    return (
        not estado
        or float(estado.get('expira_en', 0)) <= time.time()
    )


#----| Renovar la caducidad de un estado
def _renovar_estado(estado: dict[str, Any]) -> None:
    estado['expira_en'] = time.time() + CADUCIDAD_ESTADO_SEGUNDOS


#----| Crear una función síncrona de descarga
def _crear_descargador(
        bot: Any, loop: asyncio.AbstractEventLoop) -> Callable[[str], bytes]:
    """Adapta la descarga asíncrona de Telegram a la API síncrona del servicio."""
    #Así se ejecuta la coroutine en el loop activo mientras el servicio corre en un hilo.
    #----| Descargar el archivo de Telegram de forma asíncrona
    async def descargar_async(file_id: str) -> bytes:
        archivo = await bot.get_file(file_id)
        contenido = await archivo.download_as_bytearray()
        return bytes(contenido)

    #Así la API síncrona espera el resultado sin bloquear el loop del bot.
    #----| Descargar y esperar el resultado
    def descargar(file_id: str) -> bytes:
        return asyncio.run_coroutine_threadsafe(
            descargar_async(file_id), loop,
        ).result()

    return descargar


CADUCIDAD_ESTADO_SEGUNDOS = 1800
_lock_clasificar = asyncio.Lock()
_tickets_aviso_agotado: set[int] = set()
logger: logging.Logger = logger_personalizado('bot-handler', 'handler.log')
