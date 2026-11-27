"""Cliente de comunicación con la API de Groq"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Any, Dict, List, Optional
import logging
#--| Terceros
from groq import Groq
#--| Mis imports
from config.settings import settings
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('IA', 'ia.log')


## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Llamar a Groq
def llamar_groq(mensajes: List[Dict[str, Any]], respuesta_json: bool = True,
                    modelos: Optional[List[str]] = None) -> str:
    """Envia mensajes probando una lista de modelos en orden.

    Args:
        mensajes: Lista de mensajes con rol y contenido para el chat.
        respuesta_json: Indica si se fuerza formato de respuesta JSON.
        modelos: Lista ordenada de modelos; si es None usa settings.
    Returns:
        Contenido textual devuelto por el modelo.
    """
    candidatos = (modelos if modelos else
                    getattr(settings, 'GROQ_MODELS', 'qwen/qwen3.8-27b') or [settings.GROQ_MODEL])
    cliente = Groq(api_key=settings.GROQ_API_KEY)
    ultimo_error: Optional[Exception] = None

    for modelo in candidatos:
        params: Dict[str, Any] = {'model': modelo, 'messages': mensajes}
        if respuesta_json:
            params['response_format'] = {'type': 'json_object'}

        for intento in range(2):
            try:
                resp = cliente.chat.completions.create(**params)
                return resp.choices[0].message.content or ''
            except Exception as err:
                ultimo_error = err
                logger.error(
                    '[GROQ] --> Error en %s (intento %s): %s',
                    modelo, intento + 1, err)

    if ultimo_error is not None:
        raise ultimo_error
    return ''
