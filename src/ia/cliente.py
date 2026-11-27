"""Cliente de comunicación con la API de Gemini (con respaldo de Groq comentado)."""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import base64
from typing import Any, Dict, List, Optional
import logging
#--| Terceros
from google import genai
from google.genai import types
# from groq import Groq
#--| Mis imports
from config.settings import settings
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('IA', 'ia.log')


def _extraer_texto_e_imagen(mensajes: List[Dict[str, Any]]) -> tuple[str, Optional[tuple[bytes, str]]]:
    """Convierte la estructura de mensajes de chat en prompt de texto e imagen opcional."""
    partes_texto: List[str] = []
    imagen_data: Optional[tuple[bytes, str]] = None

    for msg in mensajes:
        rol = msg.get('role', '')
        contenido = msg.get('content', '')

        if isinstance(contenido, str):
            if contenido.strip():
                prefijo = f'[{rol.upper()}] ' if rol == 'system' else ''
                partes_texto.append(f'{prefijo}{contenido}')
        elif isinstance(contenido, list):
            for bloque in contenido:
                if not isinstance(bloque, dict):
                    continue
                tipo = bloque.get('type')
                if tipo == 'text' and bloque.get('text'):
                    partes_texto.append(str(bloque['text']))
                elif tipo == 'image_url' and imagen_data is None:
                    url = (bloque.get('image_url') or {}).get('url', '')
                    if url.startswith('data:') and ';base64,' in url:
                        header, b64 = url.split(';base64,', 1)
                        mime = header.replace('data:', '').strip() or 'image/jpeg'
                        imagen_data = (base64.b64decode(b64), mime)
                    elif url:
                        imagen_data = (base64.b64decode(url), 'image/jpeg')

    return '\n\n'.join(partes_texto), imagen_data


## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Llamar a Gemini (mantiene nombre llamar_groq por compatibilidad)
def llamar_modeloia(mensajes: List[Dict[str, Any]], respuesta_json: bool = True,
                modelos: Optional[List[str]] = None) -> str:
    """Envia mensajes a Gemini probando una lista de modelos en orden.

    Args:
        mensajes: Lista de mensajes con rol y contenido para el chat.
        respuesta_json: Indica si se fuerza formato de respuesta JSON.
        modelos: Lista ordenada de modelos; si es None usa settings.
    Returns:
        Contenido textual devuelto por el modelo.
    """
    modelo_por_defecto = getattr(settings, 'GEMINI_MODEL', 'gemini-flash-latest')
    candidatos = (
        modelos
        if modelos
        else getattr(settings, 'GEMINI_MODELS', None) or [modelo_por_defecto]
    )
    api_key = getattr(settings, 'GEMINI_API_KEY', '')
    cliente = genai.Client(api_key=api_key)

    prompt_texto, imagen_data = _extraer_texto_e_imagen(mensajes)
    contents: List[Any] = []
    if imagen_data is not None:
        img_bytes, mime_type = imagen_data
        contents.append(types.Part.from_bytes(data=img_bytes, mime_type=mime_type))
    if prompt_texto:
        contents.append(prompt_texto)

    config_args: Dict[str, Any] = {'temperature': 0}
    if respuesta_json:
        config_args['response_mime_type'] = 'application/json'
    config = types.GenerateContentConfig(**config_args) if config_args else None

    ultimo_error: Optional[Exception] = None

    for modelo in candidatos:
        for intento in range(2):
            try:
                resp = cliente.models.generate_content(
                    model=modelo,
                    contents=contents,
                    config=config,
                )
                return resp.text or ''
            except Exception as err:
                ultimo_error = err
                logger.error(
                    '[GEMINI] --> Error en %s (intento %s): %s',
                    modelo, intento + 1, err
                )

    if ultimo_error is not None:
        raise ultimo_error
    return ''


#----| Respaldo Groq (comentado)
# def llamar_groq_legacy(mensajes: List[Dict[str, Any]], respuesta_json: bool = True,
#                        modelos: Optional[List[str]] = None) -> str:
#     candidatos = (modelos if modelos else
#                     getattr(settings, 'GROQ_MODELS', None) or [settings.GROQ_MODEL])
#     cliente = Groq(api_key=settings.GROQ_API_KEY)
#     ultimo_error: Optional[Exception] = None
#
#     for modelo in candidatos:
#         params: Dict[str, Any] = {'model': modelo, 'messages': mensajes}
#         if respuesta_json:
#             params['response_format'] = {'type': 'json_object'}
#
#         for intento in range(2):
#             try:
#                 resp = cliente.chat.completions.create(**params)
#                 return resp.choices[0].message.content or ''
#             except Exception as err:
#                 ultimo_error = err
#                 logger.error(
#                     '[GROQ] --> Error en %s (intento %s): %s',
#                     modelo, intento + 1, err)
#
#     if ultimo_error is not None:
#         raise ultimo_error
#     return ''