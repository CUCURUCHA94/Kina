"""Aplica el esquema SQL de Kina a la base de datos configurada."""
import sys

from config.settings import settings
from src.database.conexdb import ejecutar_archivo_sql
from src.utils.logger import logger_personalizado


logger = logger_personalizado('aplicar-schema', 'schema.log')


def main() -> int:
    """Ejecuta sql/schema.sql y registra el resultado sin exponer credenciales."""
    try:
        ejecutar_archivo_sql(settings.SQL_DIR / 'schema.sql')
    except Exception as error:
        logger.error(
            '[SCHEMA] No se pudo aplicar el esquema (%s).',
            type(error).__name__,
        )
        return 1

    logger.info('[SCHEMA] Esquema aplicado correctamente.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
