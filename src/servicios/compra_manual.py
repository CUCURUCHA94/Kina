"""Servicios para interpretar, resolver y guardar compras manuales."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date, datetime, time, timedelta
import json
import math
import re
from typing import Any, Dict, Optional, Tuple
#--| Mis imports
from src.database.catalogo import (
    buscar_producto_por_alias,
    buscar_producto_por_nombre,
    insertar_producto,
    listar_productos_similares,
)
from src.database.conexdb import gestionar_conexion
from src.database.establecimientos import (
    buscar_establecimiento_por_nombre,
    insertar_establecimiento,
)
from src.database.transacciones import insertar_linea, insertar_transaccion
from src.ia.cliente import llamar_groq
from src.ia.prompts.prompt_manual import PROMPT_MANUAL
from src.servicios.normalizacion import normalizar_texto
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger = logger_personalizado('sv-compra-manual', 'compra_manual.log')
UNIDADES_VALIDAS = {'kg', 'g', 'l', 'ml', 'ud'}
CAMPOS_VALIDOS = {
    'producto', 'establecimiento', 'importe_total', 'cantidad', 'unidad',
    'fecha',
}


## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Numero
def _numero(valor: Any, campo: str) -> Optional[float]:
    """Valida un número finito, admitiendo texto decimal con coma."""
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (int, float, str)):
        raise ValueError(f'El campo {campo} debe ser numérico o null')
    try:
        numero = float(valor.replace(',', '.') if isinstance(valor, str) else valor)
    except (ValueError, OverflowError) as error:
        raise ValueError(f'El campo {campo} debe ser numérico o null') from error
    if not math.isfinite(numero):
        raise ValueError(f'El campo {campo} debe ser un número finito')
    return numero


#----| Fecha iso
def _fecha_iso(valor: Any) -> Optional[str]:
    if valor is None:
        return None
    if not isinstance(valor, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', valor):
        raise ValueError('El campo fecha debe ser una fecha ISO o null')
    try:
        return date.fromisoformat(valor).isoformat()
    except ValueError as error:
        raise ValueError('El campo fecha debe tener formato YYYY-MM-DD') from error


#----| Interpretar compra
def interpretar_compra(texto: str, hoy: date) -> Dict[str, Any]:
    """Extrae los datos de compra del texto y resuelve las fechas relativas."""
    if not isinstance(texto, str) or not texto.strip():
        raise ValueError('El texto de la compra no puede estar vacío')
    if not isinstance(hoy, date) or isinstance(hoy, datetime):
        raise ValueError('hoy debe ser una fecha')

    mensajes = [
        {'role': 'system', 'content': PROMPT_MANUAL},
        {
            'role': 'user',
            'content': f'Fecha actual: {hoy.isoformat()}\nTexto: {texto.strip()}',
        },
    ]
    respuesta = llamar_groq(mensajes, respuesta_json=True)
    try:
        datos = json.loads(respuesta)
    except json.JSONDecodeError as error:
        logger.error('[COMPRA_MANUAL] --> JSON inválido: %s', error)
        raise ValueError(f'Respuesta no es JSON válido: {error}') from error
    if not isinstance(datos, dict):
        raise ValueError('La respuesta de compra debe ser un objeto JSON')

    producto = datos.get('producto')
    establecimiento = datos.get('establecimiento')
    for campo, valor in (
            ('producto', producto), ('establecimiento', establecimiento)):
        if valor is not None and not isinstance(valor, str):
            raise ValueError(f'El campo {campo} debe ser texto o null')

    importe = _numero(datos.get('importe_total'), 'importe_total')
    cantidad = _numero(datos.get('cantidad'), 'cantidad')
    if importe is not None and importe < 0:
        raise ValueError('El importe_total no puede ser negativo')
    if cantidad is not None and cantidad <= 0:
        raise ValueError('La cantidad debe ser mayor que cero')

    unidad = datos.get('unidad')
    if unidad is not None:
        if not isinstance(unidad, str) or unidad.strip().lower() not in UNIDADES_VALIDAS:
            raise ValueError('La unidad debe ser kg, g, l, ml, ud o null')
        unidad = unidad.strip().lower()

    fecha = datos.get('fecha')
    fechas_relativas = set(
        re.findall(r'\b(hoy|ayer)\b', texto, flags=re.IGNORECASE)
    )
    if len(fechas_relativas) == 1:
        fecha_relativa_texto = next(iter(fechas_relativas)).lower()
        fecha_relativa = (
            hoy if fecha_relativa_texto == 'hoy' else hoy - timedelta(days=1)
        )
        fecha = fecha_relativa.isoformat()
    else:
        fecha = _fecha_iso(fecha)

    return {
        'producto': producto.strip() if producto and producto.strip() else None,
        'establecimiento': (
            establecimiento.strip()
            if establecimiento and establecimiento.strip()
            else None
        ),
        'importe_total': importe,
        'cantidad': cantidad,
        'unidad': unidad,
        'fecha': fecha,
    }


#----| Resolver borrador
def resolver_borrador(borrador: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Añade identificadores existentes al borrador, sin crear registros."""
    if not isinstance(borrador, dict):
        raise ValueError('El borrador debe ser un diccionario')
    producto = borrador.get('producto')
    if not isinstance(producto, str) or not producto.strip():
        return None

    resuelto = dict(borrador)
    nombre_establecimiento = borrador.get('establecimiento')
    id_establecimiento = None
    if isinstance(nombre_establecimiento, str) and nombre_establecimiento.strip():
        id_establecimiento = buscar_establecimiento_por_nombre(
            nombre_establecimiento,
        )
    coincidencia: Optional[Tuple[int, int]] = buscar_producto_por_alias(
        normalizar_texto(producto), id_establecimiento,
    )
    if coincidencia is not None:
        resuelto['id_producto'], resuelto['id_alias'] = coincidencia
    else:
        similares = listar_productos_similares(
            normalizar_texto(producto), limite=5,
        )
        exactos = [
            fila for fila in similares
            if normalizar_texto(str(fila.get('nombre_estandar') or ''))
            == normalizar_texto(producto)
        ]
        candidato = exactos[0] if exactos else (
            similares[0] if len(similares) == 1 else None
        )
        if candidato is None:
            return None
        resuelto['id_producto'] = candidato['id_producto']
        resuelto['id_alias'] = None

    if id_establecimiento is not None:
        resuelto['id_establecimiento'] = id_establecimiento
    return resuelto


#----| Actualizar campo
def actualizar_campo(
        borrador: Dict[str, Any], campo: str, valor: Any) -> Dict[str, Any]:
    """Actualiza un campo permitido del borrador tras validar su tipo."""
    if not isinstance(borrador, dict):
        raise ValueError('El borrador debe ser un diccionario')
    if not isinstance(campo, str) or campo not in CAMPOS_VALIDOS:
        raise ValueError(f'Campo no válido: {campo}')

    actualizado = dict(borrador)
    if campo in ('producto', 'establecimiento'):
        if valor is not None and not isinstance(valor, str):
            raise ValueError(f'El campo {campo} debe ser texto o null')
        valor = valor.strip() if isinstance(valor, str) else None
        valor = valor or None
    elif campo == 'importe_total':
        valor = _numero(valor, campo)
        if valor is not None and valor < 0:
            raise ValueError('El importe_total no puede ser negativo')
    elif campo == 'cantidad':
        valor = _numero(valor, campo)
        if valor is not None and valor <= 0:
            raise ValueError('La cantidad debe ser mayor que cero')
    elif campo == 'unidad':
        if valor is not None:
            if not isinstance(valor, str) or valor.strip().lower() not in UNIDADES_VALIDAS:
                raise ValueError('La unidad debe ser kg, g, l, ml, ud o null')
            valor = valor.strip().lower()
    elif campo == 'fecha':
        valor = _fecha_iso(valor)

    actualizado[campo] = valor
    if campo in ('producto', 'establecimiento'):
        actualizado.pop('id_producto', None)
        actualizado.pop('id_alias', None)
        if campo == 'establecimiento':
            actualizado.pop('id_establecimiento', None)
    return actualizado


#----| Guardar compra
def guardar_compra(borrador: Dict[str, Any]) -> int:
    """Guarda la transacción manual y su única línea de producto."""
    if not isinstance(borrador, dict):
        raise ValueError('El borrador debe ser un diccionario')
    producto = borrador.get('producto')
    importe = _numero(borrador.get('importe_total'), 'importe_total')
    if not isinstance(producto, str) or not producto.strip():
        raise ValueError('Falta el producto')
    if importe is None:
        raise ValueError('Falta el importe_total')
    if importe < 0:
        raise ValueError('El importe_total no puede ser negativo')

    cantidad = _numero(borrador.get('cantidad'), 'cantidad')
    if cantidad is not None and cantidad <= 0:
        raise ValueError('La cantidad debe ser mayor que cero')
    cantidad_linea = cantidad if cantidad is not None else 1.0
    unidad = borrador.get('unidad')
    if unidad is not None and (
            not isinstance(unidad, str)
            or unidad.strip().lower() not in UNIDADES_VALIDAS):
        raise ValueError('La unidad debe ser kg, g, l, ml, ud o null')
    unidad = unidad.strip().lower() if isinstance(unidad, str) else None

    fecha_texto = _fecha_iso(borrador.get('fecha'))
    fecha_hora = (
        datetime.combine(date.fromisoformat(fecha_texto), time.min)
        if fecha_texto is not None else None
    )
    nombre_establecimiento = borrador.get('establecimiento')
    id_establecimiento = borrador.get('id_establecimiento')
    if id_establecimiento is None and isinstance(nombre_establecimiento, str):
        nombre_establecimiento = nombre_establecimiento.strip()
        if nombre_establecimiento:
            id_establecimiento = buscar_establecimiento_por_nombre(
                nombre_establecimiento,
            )
            if id_establecimiento is None:
                id_establecimiento = insertar_establecimiento(
                    nombre_establecimiento, 'otros',
                )

    nombre_producto = producto.strip()
    id_producto = borrador.get('id_producto')
    id_alias = borrador.get('id_alias')
    if id_producto is None:
        alias_existente = buscar_producto_por_alias(
            normalizar_texto(nombre_producto), id_establecimiento,
        )
        if alias_existente is not None:
            id_producto, id_alias = alias_existente
        else:
            id_producto = buscar_producto_por_nombre(nombre_producto.lower())

    unidad_base = (
        'kg' if unidad in ('kg', 'g')
        else 'l' if unidad in ('l', 'ml')
        else 'ud'
    )
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            if id_producto is None:
                id_producto = insertar_producto(
                    nombre_estandar=nombre_producto.lower(),
                    unidad_base=unidad_base,
                    id_categoria=None,
                    cursor=cursor,
                )
            if id_producto is None:
                raise RuntimeError('No se pudo crear el producto')

            precio_unitario = (
                importe / cantidad_linea
                if unidad is not None and cantidad is not None else None
            )
            id_transaccion = insertar_transaccion(
                importe_total=importe,
                id_establecimiento=id_establecimiento,
                id_categoria=None,
                tiene_ticket=False,
                hash_ticket=None,
                origen='manual',
                fecha_hora=fecha_hora,
                estado='ok',
                cursor=cursor,
            )
            insertar_linea(
                id_transaccion=id_transaccion,
                id_producto=id_producto,
                id_alias=id_alias,
                nombre_original_ticket=nombre_producto,
                cantidad=cantidad_linea,
                unidad_medida=unidad,
                precio_unitario_medida=precio_unitario,
                importe_linea=importe,
                cursor=cursor,
            )
            return id_transaccion
