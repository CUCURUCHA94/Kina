"""Cliente de comunicación con la API de Gemini y Groq."""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import base64
from typing import Any, Dict, List, Optional
import logging
import time
#--| Terceros
from google import genai
from google.genai import types
from groq import Groq
#--| Mis imports
from config.settings import settings
from src.utils.logger import logger_personalizado

#----| Logger personalizado
# pylint: disable=unused-argument
logger: logging.Logger = logger_personalizado('IA', 'ia.log')

#----| Extraer texto e imagenes
def _extraer_texto_e_imagen(mensajes: List[Dict[str, Any]]
                            ) -> tuple[str, Optional[tuple[bytes, str]]]:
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


#----| Reintentar llamadas
def _reintentar_llamada(cliente: Any, llamada_fn: Any,
        modelo: str, logger_etiqueta: str) -> str:
    """Ejecuta una llamada con reintentos y logging de errores.

    Args:
        cliente: Cliente de la API (Gemini o Groq).
        llamada_fn: Función que realiza la llamada real.
        modelo: Nombre del modelo para el log.
        logger_etiqueta: Etiqueta para el logger (GEMINI/GROQ).
    Returns:
        Respuesta textual del modelo.
    Raises:
        Exception: La última excepción si fallan todos los intentos.
    """
    for intento in range(3):
        try:
            return llamada_fn()
        except Exception as err:
            logger.error(
                '[%s] --> Error en %s (intento %s): %s',
                logger_etiqueta, modelo, intento + 1, err)
            status_code = getattr(err, 'status_code', None)
            if status_code is None:
                status_code = getattr(err, 'code', None)
            if status_code is None:
                status_code = getattr(getattr(err, 'response', None), 'status_code', None)
            if status_code not in (429, 500, 503) or intento == 2:
                raise
            if status_code == 429:
                #Usar retry-after si lo trae la respuesta, con tope de 10s
                headers = getattr(
                    getattr(err, 'response', None), 'headers', {}) or {}
                retry_after_raw = headers.get('retry-after') or headers.get('Retry-After')
                if retry_after_raw is not None:
                    try:
                        espera = min(float(retry_after_raw), 10.0)
                    except (ValueError, TypeError):
                        espera = 2 ** intento
                else:
                    espera = 2 ** intento
            else:
                espera = 2 ** intento
            time.sleep(espera)
    return ''


## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Llamar a Gemini (mantiene nombre llamar_gemini para extracción de imágenes)
def llamar_gemini(mensajes: List[Dict[str, Any]], respuesta_json: bool = True,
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
        def _llamar(modelo_actual: str = modelo) -> str:
            resp = cliente.models.generate_content(
                model=modelo_actual,
                contents=contents,
                config=config)
            return resp.text or ''

        try:
            return _reintentar_llamada(cliente, _llamar, modelo, 'GEMINI')
        except Exception as err:
            ultimo_error = err
            logger.error('[GEMINI] --> Modelo %s fallido: %s', modelo, err)
    if ultimo_error is not None:
        raise ultimo_error
    return ''


#----| Llamar a Groq (solo texto, sin imágenes)
def llamar_groq(mensajes: List[Dict[str, Any]], respuesta_json: bool = False,
                modelos: Optional[List[str]] = None) -> str:
    """Envia mensajes a Groq probando una lista de modelos en orden.

    Args:
        mensajes: Lista de mensajes con rol y contenido para el chat.
        respuesta_json: Indica si se fuerza formato de respuesta JSON.
        modelos: Lista ordenada de modelos; si es None usa settings.
    Returns:
        Contenido textual devuelto por el modelo.
    """
    modelo_por_defecto = getattr(settings, 'GROQ_MODEL', 'openai/gpt-oss-120b')
    candidatos = (
        modelos
        if modelos
        else getattr(settings, 'GROQ_MODELS', None) or [modelo_por_defecto]
    )
    cliente = Groq(api_key=settings.GROQ_API_KEY)

    ultimo_error: Optional[Exception] = None
    for modelo in candidatos:
        def _llamar(modelo_actual: str = modelo) -> str:
            params: Dict[str, Any] = {
                'model': modelo_actual,
                'messages': mensajes,
                'temperature': 0,
            }
            if respuesta_json:
                params['response_format'] = {'type': 'json_object'}
            resp = cliente.chat.completions.create(**params)
            return resp.choices[0].message.content or ''

        try:
            return _reintentar_llamada(cliente, _llamar, modelo, 'GROQ')
        except Exception as err:
            ultimo_error = err
            logger.error('[GROQ] --> Modelo %s fallido: %s', modelo, err)
    if ultimo_error is not None:
        raise ultimo_error
    return ''
