"""Servicio de procesamiento y reintento de tickets pendientes."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import base64
import logging
from datetime import date
from typing import Any, Callable, Dict, List
#--| Mis imports
from src.database.tickets_pendientes import (
    listar_reintentables,
    marcar_error,
    marcar_procesado,
    marcar_procesando,
    obtener_pendiente,
)
from src.servicios.tickets import procesar_ticket
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado(
    'sv-tickets-pendientes', 'tickets_pendientes.log',
)

Descargar = Callable[[str], bytes]


## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Procesar pendiente
def procesar_pendiente(
        id_pendiente: int,
        descargar: Descargar) -> Dict[str, Any]:
    """Descarga y procesa un ticket pendiente, registrando su resultado."""
    pendiente = obtener_pendiente(id_pendiente)
    if pendiente is None:
        raise ValueError(f'No existe el ticket pendiente {id_pendiente}')

    marcar_procesando(id_pendiente)
    try:
        contenido: bytes = descargar(pendiente['telegram_file_id'])
        imagen_base64: str = base64.b64encode(contenido).decode('ascii')
        fecha_forzada = pendiente.get('fecha_forzada')
        if fecha_forzada is not None and not isinstance(fecha_forzada, date):
            raise TypeError('fecha_forzada debe ser una fecha')

        resultado: Dict[str, Any] = procesar_ticket(
            imagen_base64,
            fecha_forzada=fecha_forzada,
        )
        marcar_procesado(
            id_pendiente,
            resultado.get('id_transaccion'),
        )
        return resultado
    except Exception as error:
        logger.exception(
            '[PROCESAR_PENDIENTE] --> fallo en ticket %s',
            id_pendiente,
        )
        try:
            marcar_error(id_pendiente, str(error))
        except Exception:
            logger.exception(
                '[PROCESAR_PENDIENTE] --> no se pudo registrar el error '
                'del ticket %s',
                id_pendiente,
            )
        raise


def reintentar_pendientes(descargar: Descargar) -> List[Dict[str, Any]]:
    """Procesa los tickets pendientes/fallidos y continúa tras cada fallo."""
    resultados: List[Dict[str, Any]] = []
    for pendiente in listar_reintentables():
        id_pendiente = pendiente['id_pendiente']
        try:
            resultado = procesar_pendiente(id_pendiente, descargar)
        except Exception as error:
            actualizado = obtener_pendiente(id_pendiente)
            resultados.append({
                'id_pendiente': id_pendiente,
                'error': str(error),
                'intentos': int(actualizado.get('intentos', pendiente.get('intentos', 0)))
                    if actualizado else int(pendiente.get('intentos', 0)),
            })
        else:
            resultados.append({
                'id_pendiente': id_pendiente,
                'resultado': resultado,
            })
    return resultados
