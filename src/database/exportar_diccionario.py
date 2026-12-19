"""Exporta candidatos verificados para el diccionario inicial"""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import csv
import io
import logging
import sys
from decimal import Decimal
from pathlib import Path
from typing import Optional
#--| Terceros
#--| Mis imports
from config.settings import settings
from src.database.conexdb import gestionar_conexion
from src.utils.logger import logger_personalizado


#----| Logger personalizado
logger: logging.Logger = logger_personalizado(
    'exportar-diccionario', 'exportar_diccionario.log')


## -- ## -- ## -- ## --| EXPORTACIÓN|-- ## -- ## -- ## -- ##
COLUMNAS: tuple[str, ...] = (
    'producto',
    'unidad_base',
    'alias',
    'establecimiento',
    'formato_modo',
    'formato_cantidad',
    'formato_unidad',
)

CONSULTA: str = """
    SELECT
        p.nombre_estandar,
        p.unidad_base,
        a.alias,
        e.nombre,
        a.formato_modo,
        a.formato_cantidad,
        a.formato_unidad
    FROM kina.alias_productos AS a
    JOIN kina.productos AS p
        ON p.id_producto = a.id_producto
    LEFT JOIN kina.establecimientos AS e
        ON e.id_establecimiento = a.id_establecimiento
    WHERE a.verificado IS TRUE
        AND p.verificado IS TRUE
    ORDER BY
        e.nombre NULLS FIRST,
        a.alias,
        p.nombre_estandar,
        p.unidad_base,
        a.formato_modo NULLS FIRST,
        a.formato_cantidad NULLS FIRST,
        a.formato_unidad NULLS FIRST;
"""

FilaDiccionario = tuple[
    str,
    str,
    str,
    Optional[str],
    Optional[str],
    Optional[Decimal],
    Optional[str],
]


#----| Exportar candidatos verificados
def exportar_diccionario() -> bool:
    """Escribe el CSV de revisión si no hay alias que apunten a productos distintos.

    Returns:
        bool: True si se generó el CSV, False si se detectó un conflicto.
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(CONSULTA)
            filas: list[FilaDiccionario] = cursor.fetchall()

    productos_por_alias: dict[tuple[str, str], str] = {}
    for fila in filas:
        producto, _, alias, establecimiento, _, _, _ = fila
        clave: tuple[str, str] = (alias, establecimiento or '')
        producto_existente: Optional[str] = productos_por_alias.get(clave)
        if producto_existente is not None and producto_existente != producto:
            logger.warning(
                '[DICCIONARIO] --> Hay alias en conflicto; no se generó el CSV.')
            return False
        productos_por_alias[clave] = producto

    contenido = io.StringIO(newline='')
    escritor = csv.writer(contenido, lineterminator='\n')
    escritor.writerow(COLUMNAS)
    escritor.writerows(
        tuple('' if valor is None else valor for valor in fila)
        for fila in filas
    )

    ruta_salida: Path = settings.DATOS_DIR / 'diccionario_alias.revisar.csv'
    with ruta_salida.open('w', encoding='utf-8', newline='') as archivo:
        archivo.write(contenido.getvalue())

    logger.info(
        '[DICCIONARIO] --> Exportación completada: %s filas.', len(filas))
    return True


#----| Ejecutar como módulo
def main() -> int:
    """Ejecuta la exportación desde la raíz del proyecto."""
    return 0 if exportar_diccionario() else 1


if __name__ == '__main__':
    sys.exit(main())
