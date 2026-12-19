"""Aplica el esquema SQL de Kina a la base de datos configurada"""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import argparse
import logging
import sys
from typing import Optional
#--| Mis imports
from config.settings import settings
from src.database.conexdb import ejecutar_archivo_sql
from src.database.importar_diccionario import (
    DiccionarioInvalidoError,
    importar_diccionario,
)
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('aplicar-schema', 'schema.log')


## -- ## -- ## -- ## --| FUNCIONES|-- ## -- ## -- ## -- ##

#----| Aplicar esquema SQL
def main(argumentos: Optional[list[str]] = None) -> int:
    """Aplica el esquema y carga la semilla, salvo que se indique lo contrario."""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        '--sin-diccionario',
        action='store_true',
        help='Aplica solo el esquema, sin cargar el diccionario inicial.',
    )
    opciones = parser.parse_args(argumentos)

    try:
        ejecutar_archivo_sql(settings.DATOS_DIR / 'schema.sql')
    except Exception as error:
        logger.error(
            '[SCHEMA] --> no se pudo aplicar el esquema: %s',
            type(error).__name__,)
        return 1

    logger.info('[SCHEMA] --> esquema aplicado correctamente')
    if opciones.sin_diccionario:
        logger.info(
            '[DICCIONARIO] --> carga omitida; ruta: %s; añadidos: 0; '
            'existentes: 0; conflictos: 0.',
            settings.DATOS_DIR / 'diccionario_alias.csv',
        )
        return 0

    try:
        importar_diccionario()
    except DiccionarioInvalidoError as error:
        logger.error(
            '[DICCIONARIO] --> CSV inválido en %s: %s',
            settings.DATOS_DIR / 'diccionario_alias.csv',
            error,
        )
        return 1
    except Exception as error:
        logger.error(
            '[DICCIONARIO] --> no se pudo cargar el CSV: %s',
            type(error).__name__,)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
