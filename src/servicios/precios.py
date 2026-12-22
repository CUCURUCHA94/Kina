"""Servicios para resolver productos y consultar precios por unidad base."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date, datetime
from decimal import Decimal
import json
from typing import Any, Dict, List, Optional, Tuple
#--| Mis imports
from src.database.catalogo import (
    buscar_producto_por_alias_verificado,
    listar_productos,
    listar_productos_similares,
)
from src.database.conexdb import gestionar_conexion
from src.ia.cliente import llamar_groq
from src.ia.prompts.prompt_consulta import PROMPT_CONSULTA
from src.servicios.normalizacion import normalizar_texto
from src.utils.logger import logger_personalizado

#----| Logger personalizado
logger = logger_personalizado('sv-precios', 'precios.log')
MESES = (
    'ene', 'feb', 'mar', 'abr', 'may', 'jun',
    'jul', 'ago', 'sep', 'oct', 'nov', 'dic',
)


## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Interpretar consulta
def interpretar_consulta(texto: str) -> Dict[str, Optional[str]]:
    """Extrae producto y establecimiento opcional de una consulta."""
    if not isinstance(texto, str) or not texto.strip():
        raise ValueError('El texto de la consulta no puede estar vacío')
    respuesta = llamar_groq(
        [
            {'role': 'system', 'content': PROMPT_CONSULTA},
            {'role': 'user', 'content': texto.strip()},
        ],
        respuesta_json=True,
    )
    try:
        datos = json.loads(respuesta)
    except json.JSONDecodeError as error:
        logger.error('[PRECIOS] --> JSON inválido: %s', error)
        raise ValueError(f'Respuesta no es JSON válido: {error}') from error
    if not isinstance(datos, dict):
        raise ValueError('La respuesta de consulta debe ser un objeto JSON')
    resultado: Dict[str, Optional[str]] = {}
    for campo in ('producto', 'establecimiento'):
        valor = datos.get(campo)
        if valor is not None and not isinstance(valor, str):
            raise ValueError(f'El campo {campo} debe ser texto o null')
        resultado[campo] = valor.strip() or None if valor is not None else None
    return resultado


#----| Resolver producto
def resolver_producto(texto: str) -> Optional[Dict[str, Any]]:
    """Resuelve por alias genérico verificado o nombre estándar exacto."""
    if not isinstance(texto, str) or not texto.strip():
        return None
    nombre = normalizar_texto(texto)
    coincidencia = buscar_producto_por_alias_verificado(nombre)
    if coincidencia is not None:
        return coincidencia

    productos = listar_productos()
    exactos = [
        fila for fila in productos
        if normalizar_texto(str(fila.get('nombre_estandar') or '')) == nombre
    ]
    if len(exactos) != 1:
        return None
    return dict(exactos[0], id_alias=None)


#----| Ranking precio por base
def ranking_precio_por_base(
        id_producto: int,
        limite: Optional[int] = 5) -> List[Dict[str, Any]]:
    """Devuelve el último precio conocido por establecimiento, ascendente."""
    if (limite is not None
            and (isinstance(limite, bool)
                 or not isinstance(limite, int)
                 or limite <= 0)):
        raise ValueError('limite debe ser un entero positivo')
    return _consultar_ranking(id_producto, limite)


#----| Elegir el precio comparable más barato
def precio_mas_barato_por_base(
        id_producto: int,
        unidad_base: str) -> Optional[Dict[str, Any]]:
    """Busca el menor último precio comparable entre todos los establecimientos."""
    ranking = ranking_precio_por_base(id_producto, limite=None)
    comparables = [
        fila for fila in ranking
        if isinstance(fila.get('establecimiento'), str)
        and fila['establecimiento'].strip()
        and fila.get('unidad_base') == unidad_base
        and fila.get('precio_por_base') is not None
    ]
    if not comparables:
        return None
    return min(
        comparables,
        key=lambda fila: Decimal(str(fila['precio_por_base'])),
    )


#----| Consultar ranking
def _consultar_ranking(
        id_producto: int, limite: Optional[int]) -> List[Dict[str, Any]]:
    sql = """
        WITH ultimo_precio AS (
            SELECT DISTINCT ON (id_establecimiento)
                id_producto, nombre_estandar, id_establecimiento,
                establecimiento, fecha_hora, precio_por_base,
                unidad_base, cantidad_medida
            FROM kina.v_precio_por_base
            WHERE id_producto = %s
            ORDER BY id_establecimiento, fecha_hora DESC
        )
        SELECT id_producto, nombre_estandar, id_establecimiento,
               establecimiento, fecha_hora, precio_por_base,
               unidad_base, cantidad_medida
        FROM ultimo_precio
        ORDER BY precio_por_base ASC, fecha_hora DESC
    """
    parametros: Tuple[Any, ...] = (id_producto,)
    if limite is not None:
        sql += 'LIMIT %s;'
        parametros = (id_producto, limite)
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(sql, parametros)
            if cursor.description is None:
                return []
            columnas = [descripcion[0] for descripcion in cursor.description]
            return [
                dict(zip(columnas, fila)) for fila in cursor.fetchall()
            ]


#----| Contar sin medida
def contar_sin_medida(id_producto: int) -> int:
    """Cuenta líneas del producto sin precio medible que compare la vista."""
    sql = """
        SELECT COUNT(*)
        FROM kina.lineas_ticket
        WHERE id_producto = %s
            AND precio_por_base IS NULL;
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(sql, (id_producto,))
            fila = cursor.fetchone()
            if fila is None:
                raise RuntimeError('No se pudo contar las compras sin medida')
            return int(fila[0])


#----| Formatear fecha
def _formatear_fecha(valor: Any) -> str:
    if isinstance(valor, datetime):
        fecha = valor.date()
    elif isinstance(valor, date):
        fecha = valor
    elif isinstance(valor, str):
        fecha = datetime.fromisoformat(valor).date()
    else:
        raise ValueError('La fecha del precio no tiene un formato válido')
    return f'{fecha.day} {MESES[fecha.month - 1]}'


#----| Formatear precio
def _formatear_precio(valor: Any) -> str:
    numero = float(valor)
    return f'{numero:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


#----| Responder consulta
def responder_consulta(texto: str) -> str:
    """Devuelve un ranking compacto de precios por producto consultado."""
    consulta = interpretar_consulta(texto)
    producto = consulta.get('producto')
    if not producto:
        return 'No he podido identificar el producto de la consulta.'
    resultado_producto = resolver_producto(producto)
    if resultado_producto is None:
        sugerencias = listar_productos_similares(producto, 5)
        if sugerencias:
            opciones = '\n'.join(
                f'· {fila["nombre_estandar"]} ({fila["unidad_base"]})'
                for fila in sugerencias
            )
            return (
                f'No puedo identificar con seguridad «{producto}» '
                f'en el catálogo.\n¿Quizá buscabas uno de estos?\n{opciones}'
            )
        return (
            f'No puedo identificar con seguridad «{producto}» '
            'en el catálogo.'
        )

    id_producto = resultado_producto['id_producto']
    nombre_estandar = resultado_producto['nombre_estandar']
    establecimiento = consulta.get('establecimiento')
    if establecimiento:
        ranking = _consultar_ranking(id_producto, None)
        nombre_normalizado = normalizar_texto(establecimiento)
        ranking = [
            fila for fila in ranking
            if normalizar_texto(str(fila.get('establecimiento') or ''))
            == nombre_normalizado
        ]
    else:
        ranking = ranking_precio_por_base(id_producto)

    lineas = [
        f"{indice} · {fila.get('establecimiento')} · "
        f"{_formatear_precio(fila.get('precio_por_base'))} "
        f"€/{fila.get('unidad_base')} · {_formatear_fecha(fila.get('fecha_hora'))}"
        for indice, fila in enumerate(ranking, start=1)
    ]
    sin_medida = contar_sin_medida(id_producto)
    if sin_medida:
        lineas.append(f'{sin_medida} compras sin peso no incluidas')
    if not lineas:
        return (
            f'Producto: {nombre_estandar}\n'
            f'No hay precios disponibles para «{nombre_estandar}».'
        )
    return f'Producto: {nombre_estandar}\n' + '\n'.join(lineas)
