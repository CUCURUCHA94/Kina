# clasificacion.py
Módulo de inteligencia artificial encargado de clasificar líneas de ticket en lotes de hasta 20 elementos mediante Groq, normalizando nombres y unidades base, validando la coherencia del JSON devuelto y registrando incidencias en `clasificacion.log`.

### Funciones

`clasificar_lineas`: Obtiene (o reutiliza) los productos existentes del catálogo, divide las líneas en lotes de máximo 20 para consultar al modelo con `PROMPT_CLASIFICACION` en modo JSON, valida cantidad, índices y estructura de la respuesta, normaliza campos a minúsculas (usando `'ud'` por defecto si `unidad_base` no es válida) y devuelve la lista clasificada (o lanza `ValueError` si la respuesta es inválida o inconsistente).


ㅤㅤ


# cliente.py
Cliente unificado de comunicación con las APIs de Gemini (`google-genai`) y Groq (`groq`), encargado de adaptar mensajes, aplicar reintentos con espera ante errores temporales y recorrer listas de modelos candidatos registrando incidencias en `ia.log`.

### Helpers internos

`_extraer_texto_e_imagen`: Recorre una lista de mensajes tipo chat (texto plano o bloques multimodales) para concatenar el prompt de texto —anteponiendo `[SYSTEM]` a los mensajes de sistema— y decodificar la primera imagen en base64 encontrada junto con su tipo MIME.

`_reintentar_llamada`: Ejecuta hasta 3 intentos de una función de llamada a la API y, ante códigos `429`, `500` o `503`, espera de forma exponencial (o respetando `retry-after` hasta 10 segundos en `429`) antes de reintentar; si agota los intentos o el error no es reintentable, registra el fallo y propaga la excepción.

### Funciones públicas

`llamar_gemini`: Construye el contenido (imagen opcional más texto) y la configuración de generación (con `temperature=0` y JSON opcional), prueba en orden los modelos configurados en `settings` o en `modelos` usando `_reintentar_llamada` y devuelve el texto generado o relanza el último error.

`llamar_groq`: Envía los mensajes de chat (solo texto, con `temperature=0` y modo JSON opcional) recorriendo en orden los modelos candidatos de Groq con reintentos automáticos y devolviendo el contenido de la respuesta o propagando el último fallo.


ㅤㅤ


# Extraccion.py
Módulo de inteligencia artificial encargado de extraer datos estructurados de imágenes de tickets en base64 mediante Gemini, validando el JSON resultante y normalizando el tipo de establecimiento con registro en `ia.log`.

### Helpers

`_detectar_mime_base64`: Inspecciona los primeros caracteres de una cadena base64 (tras quitar espacios) para identificar si corresponde a PNG (`image/png`), WebP (`image/webp`) o, por defecto, JPEG (`image/jpeg`).

### Funciones

`extraer_ticket`: Construye un mensaje multimodal con `PROMPT_EXTRACCION` y la imagen como `data URL`, llama a `llamar_gemini` en modo JSON, valida que la respuesta sea JSON válido con `establecimiento`, `importe_total` y `lineas` (siendo esta última una lista), normaliza `tipo_establecimiento` a `'otros'` si no está entre los permitidos y devuelve el diccionario resultante.