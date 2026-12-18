"""Aplica el esquema SQL de Kina a la base de datos configurada"""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import logging
import sys
#--| Mis imports
from config.settings import settings
from src.database.conexdb import ejecutar_archivo_sql
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('aplicar-schema', 'schema.log')


## -- ## -- ## -- ## --| FUNCIONES|-- ## -- ## -- ## -- ##

#----| Aplicar esquema SQL
def main() -> int:
    """Ejecuta datos/schema.sql y registra el resultado sin exponer credenciales."""
    try:
        ejecutar_archivo_sql(settings.DATOS_DIR / 'schema.sql')
    except Exception as error:
        logger.error(
            '[SCHEMA] --> no se pudo aplicar el esquema: %s',
            type(error).__name__,)
        return 1

    logger.info('[SCHEMA] --> esquema aplicado correctamente')
    return 0


if __name__ == '__main__':
    sys.exit(main())
