"""Servicio de procesamiento de tickets de compra"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date, datetime, time
from decimal import Decimal
import hashlib
import logging
from typing import Any, Dict, List, Optional, Tuple
#--| Mis imports
from src.database.conexdb import gestionar_conexion
from src.database.establecimientos import insertar_establecimiento
from src.database.transacciones import (
    existe_transaccion,
    obtener_detalle_ticket_revision,
    guardar_revision_ticket as _guardar_revision_ticket,
    insertar_linea,
    insertar_transaccion,
    obtener_id_transaccion_por_hash,
)
from src.database.catalogo import (
    buscar_producto_por_alias,
    buscar_producto_por_alias_similar,
)
from src.ia.extraccion import extraer_ticket
from src.servicios.normalizacion import normalizar_texto
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('sv-tickets', 'tickets.log')

TOLERANCIA_CUADRE: float = 0.05
TOLERANCIA_CUADRE_DECIMAL: Decimal = Decimal('0.05')


## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Obtener ticket por revisar
def obtener_ticket_revision(
        id_transaccion: int) -> Optional[Dict[str, Any]]:
    """Obtiene el ticket y las líneas si todavía requieren revisión."""
    return obtener_detalle_ticket_revision(id_transaccion)


#----| Guardar correcciones del ticket
def corregir_ticket_revision(
        id_transaccion: int,
        importe_total: Decimal,
        cambios_lineas: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Valida las correcciones y conserva la tolerancia de cuadre existente."""
    if not importe_total.is_finite() or importe_total < 0:
        raise ValueError('El total debe ser un importe válido no negativo')
    if importe_total.as_tuple().exponent < -2:
        raise ValueError('El total no puede tener más de dos decimales')
    ids_lineas: set[int] = set()
    for linea in cambios_lineas:
        id_linea = int(linea['id_linea'])
        nombre = str(linea['nombre_original_ticket']).strip()
        importe = Decimal(str(linea['importe_linea']))
        cantidad = Decimal(str(linea['cantidad']))
        unidad_medida = linea['unidad_medida']
        if id_linea in ids_lineas:
            raise ValueError('Una línea no puede corregirse dos veces')
        if not nombre or len(nombre) > 255:
            raise ValueError('El texto de la línea no es válido')
        if not importe.is_finite() or importe < 0:
            raise ValueError('El importe de línea debe ser no negativo')
        if importe.as_tuple().exponent < -2:
            raise ValueError(
                'El importe de línea no puede tener más de dos decimales',
            )
        if (
            not cantidad.is_finite()
            or cantidad <= 0
            or cantidad.as_tuple().exponent < -3
        ):
            raise ValueError('La cantidad debe ser positiva y válida')
        if unidad_medida not in (None, 'kg', 'g', 'l', 'ml', 'ud'):
            raise ValueError('La unidad de línea no es válida')
        linea['nombre_original_ticket'] = nombre
        linea['importe_linea'] = importe
        linea['cantidad'] = cantidad
        ids_lineas.add(id_linea)
    return _guardar_revision_ticket(
        id_transaccion,
        importe_total,
        cambios_lineas,
        TOLERANCIA_CUADRE_DECIMAL,
    )


#----| Procesar ticket
def procesar_ticket(
        imagen_base64: str,
        fecha_forzada: date | None = None) -> Dict[str, Any]:
    """Procesa la imagen de un ticket: extrae datos, persiste y clasifica líneas.

    Args:
        imagen_base64: Imagen del ticket codificada en base64 (JPEG o PNG).
        fecha_forzada: Fecha que prevalece sobre la fecha extraída del ticket.

    Returns:
        Dict con claves: id_transaccion, establecimiento, importe_total,
        lineas_guardadas, lineas_sin_producto, lineas_sin_medida, descuadre,
        estado.
        Si es duplicado devuelve {'duplicado': True, 'aviso': ...}.

    Raises:
        ValueError: Si la extracción devuelve datos inválidos.
    """
    #Paso 1: comprobar duplicado por hash sha256 antes de extraer
    hash_ticket: str = hashlib.sha256(imagen_base64.encode('utf-8')).hexdigest()
    id_transaccion_existente: Optional[int] = obtener_id_transaccion_por_hash(
        hash_ticket,
    )
    if id_transaccion_existente is not None:
        logger.warning(
            '[TICKETS] --> ticket duplicado detectado: %s (id=%s)',
            hash_ticket,
            id_transaccion_existente,
        )
        return {
            'duplicado': True,
            'id_transaccion': id_transaccion_existente,
            'aviso': 'Este ticket ya fue procesado anteriormente.',
        }

    #Paso 2: extraer datos del ticket
    logger.info('[TICKETS] --> inicio extraccion de ticket')
    datos_ticket: Dict[str, Any] = extraer_ticket(imagen_base64)

    #Paso 3: obtener id del establecimiento
    nombre_establecimiento: str = (
        str(datos_ticket.get('establecimiento') or '').strip().lower()
        or 'desconocido'
    )
    tipo_establecimiento: str = str(
        datos_ticket.get('tipo_establecimiento') or 'otros',
    )
    id_establecimiento: Optional[int] = insertar_establecimiento(
        nombre_establecimiento,
        tipo_establecimiento,
    )
    logger.info('[TICKETS] --> establecimiento id: %s', id_establecimiento)

    #Paso 4: insertar transaccion y lineas en una sola conexion
    importe_total: float = float(datos_ticket.get('importe_total') or 0.0)
    lineas_ticket: List[Dict[str, Any]] = datos_ticket.get('lineas') or []
    fecha_raw: Optional[str] = datos_ticket.get('fecha')
    hora_raw: Optional[str] = datos_ticket.get('hora')
    fecha_hora: Optional[datetime] = None
    fecha_ticket: date | None = fecha_forzada
    if fecha_ticket is None and fecha_raw:
        try:
            fecha_ticket = datetime.strptime(fecha_raw, '%Y-%m-%d').date()
        except (TypeError, ValueError):
            logger.warning(
                '[TICKETS] --> fecha invalida (%s), usando NOW()',
                fecha_raw,
            )
    fecha_estimada: bool = fecha_ticket is None

    if fecha_ticket is not None:
        hora_ticket: time = time(12, 0, 0)
        if hora_raw:
            try:
                hora_ticket = datetime.strptime(hora_raw, '%H:%M:%S').time()
            except (TypeError, ValueError):
                logger.warning(
                    '[TICKETS] --> hora invalida (%s), usando 12:00:00',
                    hora_raw,
                )
        fecha_hora = datetime.combine(fecha_ticket, hora_ticket)

    if existe_transaccion(
            id_establecimiento,
            fecha_hora,
            importe_total):
        logger.warning(
            '[TICKETS] --> transacción duplicada por establecimiento, fecha e importe',
        )
        return {
            'duplicado': True,
            'aviso': (
                'Ya existe una transacción de este establecimiento con '
                'la misma fecha e importe.'
            ),
        }

    id_transaccion: int
    lineas_guardadas: int = 0
    lineas_sin_producto: int = 0
    lineas_sin_medida: int = 0
    #Paso 6: comprobar cuadre de importes
    suma_lineas: float = sum(
        float(linea.get('importe_linea') or 0.0)
        for linea in lineas_ticket
    )
    diferencia: float = abs(suma_lineas - importe_total)
    estado: str = 'revisar' if diferencia > TOLERANCIA_CUADRE else 'ok'
    descuadre: float = round(diferencia, 2) if estado == 'revisar' else 0.0

    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            id_transaccion = insertar_transaccion(
                importe_total=importe_total,
                id_establecimiento=id_establecimiento,
                id_categoria=None,
                tiene_ticket=True,
                hash_ticket=hash_ticket,
                origen='ticket',
                fecha_hora=fecha_hora,
                estado=estado,
                cursor=cursor,
            )
            logger.info(
                '[TICKETS] --> transaccion insertada id: %s', id_transaccion,
            )

            for linea in lineas_ticket:
                nombre_original: str = str(
                    linea.get('nombre_original_ticket') or '',
                )
                cantidad_raw = linea.get('cantidad')
                cantidad: float = (
                    float(cantidad_raw) if cantidad_raw is not None else 1.0
                )
                unidad_medida: Optional[str] = linea.get('unidad_medida')
                precio_unitario: Optional[float] = linea.get(
                    'precio_unitario_medida',
                )
                importe_linea: float = float(linea.get('importe_linea') or 0.0)

                if importe_linea < 0:
                    logger.info(
                        '[TICKETS] --> descuento (%s: %s) restado del total',
                        nombre_original, importe_linea,
                    )
                    continue

                #Paso 5: buscar producto (solo si importe no es negativo)
                id_producto: Optional[int] = None
                id_alias: Optional[int] = None

                nombre_norm: str = normalizar_texto(nombre_original)
                coincidencia: Optional[Tuple[int, int]] = (
                    buscar_producto_por_alias(
                        nombre_norm, id_establecimiento,
                    )
                )
                if coincidencia is None:
                    coincidencia = buscar_producto_por_alias_similar(
                        nombre_norm,
                        id_establecimiento,
                    )
                if coincidencia is not None:
                    id_producto, id_alias = coincidencia
                else:
                    lineas_sin_producto += 1
                if unidad_medida is None:
                    lineas_sin_medida += 1

                insertar_linea(
                    id_transaccion=id_transaccion,
                    id_producto=id_producto,
                    id_alias=id_alias,
                    nombre_original_ticket=nombre_original,
                    cantidad=cantidad,
                    unidad_medida=unidad_medida,
                    precio_unitario_medida=precio_unitario,
                    importe_linea=importe_linea,
                    cursor=cursor,
                )
                lineas_guardadas += 1

    if estado == 'revisar':
        logger.warning(
            '[TICKETS] --> ticket marcado para revisión manual: diferencia=%s',
            diferencia,
        )

    logger.info(
        '[TICKETS] --> ticket procesado: %s lineas, %s sin producto',
        lineas_guardadas, lineas_sin_producto,
    )

    resultado: Dict[str, Any] = {
        'id_transaccion': id_transaccion,
        'establecimiento': nombre_establecimiento,
        'importe_total': importe_total,
        'lineas_guardadas': lineas_guardadas,
        'lineas_sin_producto': lineas_sin_producto,
        'lineas_sin_medida': lineas_sin_medida,
        'descuadre': descuadre,
        'estado': estado,
    }
    if fecha_estimada:
        resultado['fecha_estimada'] = True
    return resultado
