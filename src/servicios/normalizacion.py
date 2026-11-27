"""Utilidades de normalización de texto para el catálogo de Kina"""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import re
import unicodedata


## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Normalizar texto
def normalizar_texto(texto: str) -> str:
    """Normaliza un texto a minúsculas sin tildes ni puntuación.

    Args:
        texto: Cadena de entrada a normalizar.
    Returns:
        Cadena normalizada con espacios colapsados y sin extremos.
    """
    limpio = texto.lower()
    descompuesto = unicodedata.normalize('NFKD', limpio)
    sin_tildes = ''.join(
        c for c in descompuesto if not unicodedata.combining(c)
    )
    sin_puntuacion = re.sub(r'[^\w\s]|_', ' ', sin_tildes)
    return re.sub(r'\s+', ' ', sin_puntuacion).strip()
