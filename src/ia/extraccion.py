"""Extracción de datos de tickets mediante IA"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Any, Dict, List
import json
import logging
#--| Mis imports
from src.ia.prompts.prompt_extraccion import PROMPT_EXTRACCION
from src.ia.cliente import llamar_modeloia
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('ia_extraccion', 'ia.log')

#----| Tipos válidos de establecimiento
_TIPOS_VALIDOS = {'supermercado', 'gasolinera', 'farmacia', 'restaurante', 'otros'}


def _detectar_mime_base64(imagen_base64: str) -> str:
    """Detecta el tipo MIME básico de una imagen codificada en base64."""
    limpio = imagen_base64.strip()
    if limpio.startswith('iVBORw0KGg'):
        return 'image/png'
    if limpio.startswith('UklGR'):
        return 'image/webp'
    return 'image/jpeg'


## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Extraer ticket
def extraer_ticket(imagen_base64: str) -> Dict[str, Any]:
    """Extrae datos estructurados de un ticket a partir de su imagen en base64.

    Lee el prompt desde la variable PROMPT_EXTRACCION, envía la imagen al modelo
    como data URL y valida el JSON devuelto.

    Args:
        imagen_base64: Imagen del ticket codificada en base64 (JPEG, JPG, PNG o WebP).

    Returns:
        Dict con claves: establecimiento, tipo_establecimiento, fecha_hora,
        importe_total y lineas.

    Raises:
        ValueError: Si el JSON recibido es inválido o le faltan campos clave.
    """
    prompt_sistema = PROMPT_EXTRACCION
    mime_type = _detectar_mime_base64(imagen_base64)
    data_url = f'data:{mime_type};base64,{imagen_base64}'

    mensajes: List[Dict[str, Any]] = [
        {'role': 'system', 'content': prompt_sistema},
        {
            'role': 'user',
            'content': [
                {
                    'type': 'image_url',
                    'image_url': {'url': data_url},
                },
                {
                    'type': 'text',
                    'text': 'Extrae los datos de este ticket.',
                },
            ],
        },
    ]

    respuesta_raw = llamar_modeloia(mensajes, respuesta_json=True)

    try:
        datos: Dict[str, Any] = json.loads(respuesta_raw)
    except json.JSONDecodeError as e:
        logger.error('[EXTRACCION] --> JSON inválido recibido del modelo: %s', e)
        raise ValueError(f'Respuesta del modelo no es JSON válido: {e}') from e

    #Validación de campos obligatorios
    campos_obligatorios = ('establecimiento', 'importe_total', 'lineas')
    for campo in campos_obligatorios:
        if campo not in datos:
            logger.error('[EXTRACCION] --> Falta campo obligatorio: %s', campo)
            raise ValueError(f'JSON del modelo no contiene el campo obligatorio: {campo}')

    if not isinstance(datos.get('lineas'), list):
        raise ValueError('El campo lineas debe ser una lista')

    #Normalizar tipo_establecimiento
    tipo = datos.get('tipo_establecimiento', '')
    if tipo not in _TIPOS_VALIDOS:
        logger.warning('[EXTRACCION] --> tipo_establecimiento inválido (%s), usando "otros"', tipo)
        datos['tipo_establecimiento'] = 'otros'

    return datos
