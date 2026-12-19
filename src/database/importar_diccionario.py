"""Carga el diccionario inicial verificado desde un archivo CSV"""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import csv
import logging
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal, Optional
#--| Terceros
#--| Mis imports
from config.settings import settings
from src.database.conexdb import gestionar_conexion
from src.utils.logger import logger_personalizado


#----| Logger personalizado
logger: logging.Logger = logger_personalizado(
    'importar-diccionario', 'importar_diccionario.log')


## -- ## -- ## -- ## --| CONSTANTES|-- ## -- ## -- ## -- ##
CABECERA: tuple[str, ...] = (
    'producto',
    'unidad_base',
    'alias',
    'establecimiento',
    'formato_modo',
    'formato_cantidad',
    'formato_unidad',
)
UNIDADES_BASE: frozenset[str] = frozenset(('kg', 'l', 'ud'))
MODOS_FORMATO: frozenset[str] = frozenset(('fijo', 'variable'))
UNIDADES_FORMATO: frozenset[str] = UNIDADES_BASE


## -- ## -- ## -- ## --| TIPOS|-- ## -- ## -- ## -- ##
class DiccionarioInvalidoError(ValueError):
    """Indica que el CSV no cumple el formato de la semilla."""


@dataclass(frozen=True)
class FilaDiccionario:
    producto: str
    unidad_base: str
    alias: str
    establecimiento: Optional[str]
    formato_modo: Optional[str]
    formato_cantidad: Optional[Decimal]
    formato_unidad: Optional[str]


@dataclass(frozen=True)
class ResumenImportacion:
    cargado: bool
    anadidos: int
    existentes: int
    conflictos: int


## -- ## -- ## -- ## --| LECTURA Y VALIDACIÓN|-- ## -- ## -- ## -- ##
#----| Validar un campo de texto
def _validar_texto(
        valor: str,
        campo: str,
        maximo: int,
        numero_fila: int,
        obligatorio: bool = False) -> Optional[str]:
    if '\x00' in valor or len(valor) > maximo:
        raise DiccionarioInvalidoError(
            f'Fila {numero_fila}: valor no válido para {campo}.')
    if obligatorio and not valor.strip():
        raise DiccionarioInvalidoError(
            f'Fila {numero_fila}: falta el valor de {campo}.')
    if not obligatorio and valor and not valor.strip():
        raise DiccionarioInvalidoError(
            f'Fila {numero_fila}: valor no válido para {campo}.')
    return valor or None


#----| Validar un valor de formato
def _validar_opcion(
        valor: str,
        campo: str,
        opciones: frozenset[str],
        numero_fila: int) -> Optional[str]:
    if not valor:
        return None
    if valor not in opciones:
        raise DiccionarioInvalidoError(
            f'Fila {numero_fila}: valor no permitido para {campo}.')
    return valor


#----| Validar la cantidad de formato
def _validar_cantidad(valor: str, numero_fila: int) -> Optional[Decimal]:
    if not valor:
        return None
    try:
        cantidad = Decimal(valor)
    except InvalidOperation as error:
        raise DiccionarioInvalidoError(
            f'Fila {numero_fila}: formato_cantidad no es numérico.') from error

    if not cantidad.is_finite() or cantidad <= 0 or cantidad >= Decimal('10000000'):
        raise DiccionarioInvalidoError(
            f'Fila {numero_fila}: formato_cantidad no es válido.')

    exponente = cantidad.as_tuple().exponent
    digitos = list(cantidad.as_tuple().digits)
    while exponente < -3 and digitos and digitos[-1] == 0:
        digitos.pop()
        exponente += 1
    if exponente < -3:
        raise DiccionarioInvalidoError(
            f'Fila {numero_fila}: formato_cantidad excede tres decimales.')
    return cantidad


#----| Validar una fila del CSV
def _validar_fila(valores: list[str], numero_fila: int) -> FilaDiccionario:
    producto = _validar_texto(valores[0], 'producto', 150, numero_fila, True)
    unidad_base = valores[1]
    alias = _validar_texto(valores[2], 'alias', 255, numero_fila, True)
    establecimiento = _validar_texto(
        valores[3], 'establecimiento', 150, numero_fila)
    formato_modo = _validar_opcion(
        valores[4], 'formato_modo', MODOS_FORMATO, numero_fila)
    formato_cantidad = _validar_cantidad(valores[5], numero_fila)
    formato_unidad = _validar_opcion(
        valores[6], 'formato_unidad', UNIDADES_FORMATO, numero_fila)

    if unidad_base not in UNIDADES_BASE:
        raise DiccionarioInvalidoError(
            f'Fila {numero_fila}: valor no permitido para unidad_base.')
    return FilaDiccionario(
        producto=producto or '',
        unidad_base=unidad_base,
        alias=alias or '',
        establecimiento=establecimiento,
        formato_modo=formato_modo,
        formato_cantidad=formato_cantidad,
        formato_unidad=formato_unidad,
    )


#----| Leer y validar el CSV completo
def _leer_diccionario(ruta: Path) -> Optional[list[FilaDiccionario]]:
    try:
        with ruta.open('r', encoding='utf-8', newline='') as archivo:
            lector = csv.reader(archivo, strict=True)
            try:
                cabecera = next(lector)
            except StopIteration as error:
                raise DiccionarioInvalidoError(
                    'El CSV está vacío y no contiene la cabecera.') from error
            if tuple(cabecera) != CABECERA:
                raise DiccionarioInvalidoError(
                    'La cabecera del CSV no coincide con la requerida.')

            filas: list[FilaDiccionario] = []
            asignaciones: dict[tuple[str, str], str] = {}
            unidades_producto: dict[str, str] = {}
            for numero_fila, valores in enumerate(lector, start=2):
                if len(valores) != len(CABECERA):
                    raise DiccionarioInvalidoError(
                        f'Fila {numero_fila}: número de columnas no válido.')
                fila = _validar_fila(valores, numero_fila)
                clave_producto = fila.producto.casefold()
                unidad_existente = unidades_producto.get(clave_producto)
                if (unidad_existente is not None
                        and unidad_existente != fila.unidad_base):
                    raise DiccionarioInvalidoError(
                        f'Fila {numero_fila}: el producto tiene unidades '
                        'incompatibles.')
                unidades_producto[clave_producto] = fila.unidad_base

                clave_alias = (
                    fila.alias, fila.establecimiento or '',
                )
                producto_alias = asignaciones.get(clave_alias)
                if (producto_alias is not None
                        and producto_alias != clave_producto):
                    raise DiccionarioInvalidoError(
                        f'Fila {numero_fila}: un alias de la tienda se asigna '
                        'a productos distintos.')
                asignaciones[clave_alias] = clave_producto
                filas.append(fila)
            return filas
    except FileNotFoundError:
        return None
    except UnicodeDecodeError as error:
        raise DiccionarioInvalidoError(
            'El CSV debe estar codificado en UTF-8.') from error
    except csv.Error as error:
        raise DiccionarioInvalidoError(
            'El CSV no tiene un formato válido.') from error
    except OSError as error:
        raise DiccionarioInvalidoError(
            'No se pudo leer el CSV.') from error


## -- ## -- ## -- ## --| CARGA TRANSACCIONAL|-- ## -- ## -- ## -- ##
#----| Comprobar si el alias existente coincide con la fila
def _alias_coincide(
        alias_existente: tuple[
            int, Optional[str], Optional[Decimal], Optional[str]],
        id_producto: int,
        fila: FilaDiccionario) -> bool:
    return alias_existente == (
        id_producto,
        fila.formato_modo,
        fila.formato_cantidad,
        fila.formato_unidad,
    )


#----| Importar una fila ya validada
def _importar_fila(
        cursor: Optional[Any],
        fila: FilaDiccionario) -> Literal['anadido', 'existente', 'conflicto']:
    if cursor is None:
        raise ValueError('Se requiere un cursor para importar una fila.')

    cursor.execute(
        """
        SELECT id_producto, unidad_base
        FROM kina.productos
        WHERE lower(nombre_estandar) = lower(%s)
        FOR UPDATE;
        """,
        (fila.producto,),
    )
    producto_existente = cursor.fetchone()
    if (producto_existente is not None
            and producto_existente[1] != fila.unidad_base):
        return 'conflicto'

    id_establecimiento: Optional[int] = None
    if fila.establecimiento is not None:
        cursor.execute(
            """
            SELECT id_establecimiento
            FROM kina.establecimientos
            WHERE nombre = %s
            FOR UPDATE;
            """,
            (fila.establecimiento,),
        )
        establecimiento_existente = cursor.fetchone()
        if establecimiento_existente is not None:
            id_establecimiento = establecimiento_existente[0]

    if fila.establecimiento is None or id_establecimiento is not None:
        cursor.execute(
            """
            SELECT id_producto, formato_modo, formato_cantidad, formato_unidad
            FROM kina.alias_productos
            WHERE alias = %s
                AND id_establecimiento IS NOT DISTINCT FROM %s
            FOR UPDATE;
            """,
            (fila.alias, id_establecimiento),
        )
        alias_existentes = cursor.fetchall()
        if alias_existentes:
            if producto_existente is None:
                return 'conflicto'
            id_producto_existente = producto_existente[0]
            if all(
                    _alias_coincide(
                        alias_existente, id_producto_existente, fila)
                    for alias_existente in alias_existentes):
                return 'existente'
            return 'conflicto'

    if producto_existente is None:
        cursor.execute(
            """
            INSERT INTO kina.productos
                (nombre_estandar, unidad_base, verificado)
            VALUES (%s, %s, TRUE)
            RETURNING id_producto;
            """,
            (fila.producto, fila.unidad_base),
        )
        producto_nuevo = cursor.fetchone()
        if producto_nuevo is None:
            raise RuntimeError('No se pudo crear el producto del diccionario.')
        id_producto = producto_nuevo[0]
    else:
        id_producto = producto_existente[0]

    if fila.establecimiento is not None and id_establecimiento is None:
        cursor.execute(
            """
            INSERT INTO kina.establecimientos (nombre)
            VALUES (%s)
            RETURNING id_establecimiento;
            """,
            (fila.establecimiento,),
        )
        establecimiento_nuevo = cursor.fetchone()
        if establecimiento_nuevo is None:
            raise RuntimeError(
                'No se pudo crear el establecimiento del diccionario.')
        id_establecimiento = establecimiento_nuevo[0]

    cursor.execute(
        """
        INSERT INTO kina.alias_productos (
            id_producto,
            id_establecimiento,
            alias,
            origen,
            verificado,
            formato_modo,
            formato_cantidad,
            formato_unidad
        )
        VALUES (%s, %s, %s, %s, TRUE, %s, %s, %s);
        """,
        (
            id_producto,
            id_establecimiento,
            fila.alias,
            'manual',
            fila.formato_modo,
            fila.formato_cantidad,
            fila.formato_unidad,
        ),
    )
    return 'anadido'


#----| Importar el diccionario inicial
def importar_diccionario(
        cursor: Optional[Any] = None,
        registrar: bool = True) -> ResumenImportacion:
    """Valida e importa la semilla de datos/diccionario_alias.csv.

    Args:
        cursor: Cursor transaccional opcional para reutilizar una conexión.
        registrar: Indica si se registra el resumen de importación.

    Returns:
        ResumenImportacion: Resultado resumido de la carga.
    """
    ruta: Path = settings.DATOS_DIR / 'diccionario_alias.csv'
    filas = _leer_diccionario(ruta)
    if filas is None:
        resumen = ResumenImportacion(False, 0, 0, 0)
        if registrar:
            _registrar_resumen(ruta, resumen)
        return resumen

    def importar_filas(cursor_importacion: Any) -> tuple[int, int, int]:
        anadidos = 0
        existentes = 0
        conflictos = 0
        for fila in filas:
            resultado = _importar_fila(cursor_importacion, fila)
            if resultado == 'anadido':
                anadidos += 1
            elif resultado == 'existente':
                existentes += 1
            else:
                conflictos += 1
        return anadidos, existentes, conflictos

    if cursor is None:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor_importacion:
                anadidos, existentes, conflictos = importar_filas(
                    cursor_importacion)
    else:
        anadidos, existentes, conflictos = importar_filas(cursor)

    resumen = ResumenImportacion(True, anadidos, existentes, conflictos)
    if registrar:
        _registrar_resumen(ruta, resumen)
    return resumen


#----| Registrar el resumen sin mostrar filas
def _registrar_resumen(ruta: Path, resumen: ResumenImportacion) -> None:
    estado = (
        'Semilla cargada'
        if resumen.cargado else 'No se cargó ninguna semilla'
    )
    logger.info(
        '[DICCIONARIO] --> %s; ruta: %s; añadidos: %s; existentes: %s; '
        'conflictos: %s.',
        estado,
        ruta,
        resumen.anadidos,
        resumen.existentes,
        resumen.conflictos,
    )
