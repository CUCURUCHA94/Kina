"""Módulo de acceso a datos del catálogo bajo el esquema `kina`."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Optional, Tuple, List, Dict, Any
import logging
from contextlib import contextmanager
#--| Mis imports
from src.database.conexdb import gestionar_conexion
from src.servicios.normalizacion import normalizar_texto
from src.utils.logger import logger_personalizado
#----| Logger personalizado
logger: logging.Logger = logger_personalizado('db-catalogo', 'catalogo.log')

UMBRAL_SIMILITUD_PRODUCTOS = 0.3
UMBRAL_SIMILITUD_ALIAS = 0.5
MARGEN_SIMILITUD_AMBIGUA = 0.05


## -- ## -- ## -- ## --| HELPERS|-- ## -- ## -- ## -- ##

#----| Helper: obtener cursor
@contextmanager
def _obtener_cursor(cursor: Optional[Any] = None):
    """
    Yield un cursor; si no se pasa uno, abre conexión y cursor.
    """
    if cursor is not None:
        yield cursor
    else:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cur:
                yield cur


## -- ## -- ## -- ## --| CATEGORIAS|-- ## -- ## -- ## -- ##

#----| Crear categoría
def crear_categoria(nombre: str) -> Tuple[int, bool]:
    """Crea una categoría normalizada o devuelve la existente (sin distinguir mayúsculas)."""
    nombre_limpio = nombre.strip().lower()
    if not nombre_limpio:
        raise ValueError('El nombre de la categoría no puede estar vacío')
    sql = """
        INSERT INTO kina.Categorias (nombre) VALUES (%s)
        ON CONFLICT ((lower(nombre))) DO NOTHING
        RETURNING id_categoria;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (nombre_limpio,))
            fila = cur.fetchone()
            if fila is not None:
                return fila[0], True
            cur.execute(
                'SELECT id_categoria FROM kina.Categorias WHERE lower(nombre) = %s;',
                (nombre_limpio,),
            )
            fila = cur.fetchone()
            if fila is None:
                raise RuntimeError('No se pudo obtener la categoría creada')
            return fila[0], False
    except Exception as e:
        logger.error('[CATALOGO] --> Error al crear categoría: %s', e)
        raise


#----| Renombrar categoría
def renombrar_categoria(id_categoria: int, nuevo_nombre: str) -> str:
    """Renombra categoría; devuelve 'ok', 'no_existe' o 'duplicada'."""
    nombre_limpio = nuevo_nombre.strip().lower()
    if not nombre_limpio:
        raise ValueError('El nombre de la categoría no puede estar vacío')
    try:
        with _obtener_cursor() as cur:
            cur.execute(
                'SELECT id_categoria FROM kina.Categorias WHERE id_categoria = %s;',
                (id_categoria,),
            )
            if cur.fetchone() is None:
                return 'no_existe'
            cur.execute(
                '''SELECT id_categoria FROM kina.Categorias
                    WHERE lower(nombre) = %s AND id_categoria <> %s;''',
                (nombre_limpio, id_categoria),
            )
            if cur.fetchone() is not None:
                return 'duplicada'
            cur.execute(
                'UPDATE kina.Categorias SET nombre = %s WHERE id_categoria = %s;',
                (nombre_limpio, id_categoria),
            )
            return 'ok'
    except Exception as e:
        logger.error('[CATALOGO] --> Error al renombrar categoría: %s', e)
        raise


#----| Fusionar categoría
def fusionar_categorias(id_origen: int, id_destino: int) -> None:
    """Mueve productos y transacciones a la categoría destino y elimina origen."""
    if id_origen == id_destino:
        raise ValueError('La categoría origen y destino deben ser distintas')
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cur:
                cur.execute(
                    'SELECT id_categoria FROM kina.Categorias WHERE id_categoria IN (%s, %s);',
                    (id_origen, id_destino),
                )
                if len(cur.fetchall()) != 2:
                    raise ValueError('No existe alguna de las categorías')
                cur.execute(
                    'UPDATE kina.Productos SET id_categoria = %s WHERE id_categoria = %s;',
                    (id_destino, id_origen))
                cur.execute(
                    'UPDATE kina.Transacciones SET id_categoria = %s WHERE id_categoria = %s;',
                    (id_destino, id_origen))
                cur.execute(
                    'DELETE FROM kina.Categorias WHERE id_categoria = %s;', (id_origen,))
    except Exception as e:
        logger.error('[CATALOGO] --> Error al fusionar categorías: %s', e)
        raise


#----| Listar categorías
def listar_categorias() -> List[Dict[str, Any]]:
    """Devuelve todas las categorías con id y nombre.

    Returns:
        List[Dict]: Lista de diccionarios con id_categoria y nombre.
    """
    sql = """
        SELECT id_categoria, nombre FROM kina.Categorias
        ORDER BY id_categoria;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql)
            if cur.description is None:
                return []
            cols = [desc[0] for desc in cur.description]
            resultados = [dict(zip(cols, fila)) for fila in cur.fetchall()]
            return resultados
    except Exception as e:
        logger.error('[CATALOGO] --> Error al listar categorías: %s', e)
        raise


## -- ## -- ## -- ## --| PRODUCTOS|-- ## -- ## -- ## -- ##

#----| Renombrar producto
def renombrar_producto(id_producto: int, nuevo_nombre: str) -> str:
    """Renombra producto normalizando su nombre y evitando duplicados."""
    nombre_limpio = normalizar_texto(nuevo_nombre)
    if not nombre_limpio:
        raise ValueError('El nombre del producto no puede estar vacío')
    try:
        with _obtener_cursor() as cur:
            cur.execute(
                'SELECT id_producto FROM kina.Productos WHERE id_producto = %s;',
                (id_producto,),
            )
            if cur.fetchone() is None:
                return 'no_existe'
            id_existente = buscar_producto_por_nombre(nombre_limpio)
            if id_existente is not None and id_existente != id_producto:
                return 'duplicado'
            cur.execute(
                'UPDATE kina.Productos SET nombre_estandar = %s WHERE id_producto = %s;',
                (nombre_limpio, id_producto),
            )
            return 'ok'
    except Exception as e:
        logger.error('[CATALOGO] --> Error al renombrar producto: %s', e)
        raise


#----| Insertar producto
def insertar_producto(nombre_estandar: str, unidad_base: str,
                        id_categoria: Optional[int],
                        cursor: Optional[Any] = None) -> Optional[int]:
    """Inserta un producto; si ya existe, devuelve su id.

    Args:
        nombre_estandar: Nombre limpio del producto.
        unidad_base: Unidad base del producto.
        id_categoria: Id de categoría (puede ser None).
        cursor: Cursor opcional para reutilizar transacción.
    Returns:
        int|None: Id del producto o None si falla.
    """
    if not nombre_estandar:
        logger.warning('[CATALOGO] --> Producto sin nombre')
        return None
    sql_insert = """
        INSERT INTO kina.Productos (nombre_estandar, unidad_base, id_categoria)
        VALUES (%s, %s, %s)
        ON CONFLICT (nombre_estandar) DO NOTHING
        RETURNING id_producto;
    """
    sql_select = """
        SELECT id_producto FROM kina.Productos WHERE nombre_estandar = %s;
    """
    try:
        with _obtener_cursor(cursor) as cur:
            cur.execute(sql_insert,
                            (nombre_estandar, unidad_base, id_categoria))
            fila = cur.fetchone()
            if fila is None:
                cur.execute(sql_select, (nombre_estandar, ))
                fila = cur.fetchone()
            if fila is None:
                logger.error('[CATALOGO] --> ID de producto no devuelto')
                raise RuntimeError('Fallo al obtener id producto')
            return fila[0]
    except Exception as e:
        logger.error('[CATALOGO] --> Error al insertar producto: %s', e)
        raise


#----| Buscar producto por nombre estandar
def buscar_producto_por_nombre(nombre_estandar: str) -> Optional[int]:
    """Devuelve el id_producto para un nombre_estandar exacto, o None.

    Args:
        nombre_estandar: Nombre limpio del producto.
    Returns:
        int|None: Id del producto o None si no existe.
    """
    sql = """
        SELECT id_producto FROM kina.Productos
        WHERE nombre_estandar = %s;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (nombre_estandar,))
            fila = cur.fetchone()
            return fila[0] if fila else None
    except Exception as e:
        logger.error('[CATALOGO] --> Error al buscar producto por nombre: %s', e)
        raise


#----| Listar productos
def listar_productos() -> List[Dict[str, Any]]:
    """Devuelve todos los productos con id, nombre y unidad_base.

    Returns:
        List[Dict]: Lista con id_producto, nombre_estandar, unidad_base.
    """
    sql = """
        SELECT id_producto, nombre_estandar, unidad_base
        FROM kina.Productos
        ORDER BY id_producto;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql)
            if cur.description is None:
                return []
            cols = [desc[0] for desc in cur.description]
            return [dict(zip(cols, fila)) for fila in cur.fetchall()]
    except Exception as e:
        logger.error('[CATALOGO] --> Error al listar productos: %s', e)
        raise


#----| Listar productos similares
def listar_productos_similares(
        texto: str, limite: int = 5) -> List[Dict[str, Any]]:
    """Devuelve coincidencias por subcadena y similitud trigram.

    Args:
        texto: Nombre parcial o aproximado del producto.
        limite: Número máximo de productos devueltos.
    Returns:
        Lista de productos con id_producto, nombre_estandar y unidad_base.
    """
    if not texto:
        return []
    sql = """
        SELECT id_producto, nombre_estandar, unidad_base
        FROM kina.Productos
        WHERE nombre_estandar ILIKE %s
            OR similarity(lower(nombre_estandar), lower(%s)) >= %s
        ORDER BY (nombre_estandar ILIKE %s) DESC,
            similarity(lower(nombre_estandar), lower(%s)) DESC,
            nombre_estandar
        LIMIT %s;
    """
    try:
        with _obtener_cursor() as cur:
            patron = f'%{texto}%'
            cur.execute(
                sql,
                (
                    patron,
                    texto,
                    UMBRAL_SIMILITUD_PRODUCTOS,
                    patron,
                    texto,
                    limite,
                ),
            )
            if cur.description is None:
                return []
            cols = [desc[0] for desc in cur.description]
            return [dict(zip(cols, fila)) for fila in cur.fetchall()]
    except Exception as e:
        logger.error('[CATALOGO] --> Error al listar productos similares: %s', e)
        raise


#----| Buscar alias verificado por similitud
def buscar_producto_por_alias_similar(
        alias: str,
        id_establecimiento: Optional[int]) -> Optional[Tuple[int, int]]:
    """Busca un alias verificado similar sin resolver empates dudosos."""
    sql = """
        SELECT a.id_producto, a.id_alias,
                similarity(a.alias, %s) AS similitud,
                a.id_establecimiento
        FROM kina.alias_productos a
        JOIN kina.productos p ON p.id_producto = a.id_producto
        WHERE a.verificado IS TRUE
            AND p.verificado IS TRUE
            AND (a.id_establecimiento = %s
                OR a.id_establecimiento IS NULL)
            AND similarity(a.alias, %s) >= %s
        ORDER BY similitud DESC,
            (a.id_establecimiento = %s) DESC,
            a.id_alias;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(
                sql,
                (
                    alias,
                    id_establecimiento,
                    alias,
                    UMBRAL_SIMILITUD_ALIAS,
                    id_establecimiento,
                ),
            )
            filas = cur.fetchall()
            por_producto: dict[int, tuple[int, float, bool]] = {}
            for id_producto, id_alias, similitud, id_est in filas:
                es_local = id_est == id_establecimiento
                anterior = por_producto.get(id_producto)
                candidato = (id_alias, float(similitud), es_local)
                if (
                    anterior is None
                    or candidato[1] > anterior[1]
                    or (
                        candidato[1] == anterior[1]
                        and candidato[2]
                        and not anterior[2]
                    )
                ):
                    por_producto[id_producto] = candidato

            candidatos = sorted(
                (
                    (id_producto, id_alias, similitud)
                    for id_producto, (id_alias, similitud, _) in
                    por_producto.items()
                ),
                key=lambda fila: (-fila[2], fila[0]),
            )
            if not candidatos:
                return None
            if (
                len(candidatos) > 1
                and candidatos[0][2] - candidatos[1][2]
                < MARGEN_SIMILITUD_AMBIGUA
            ):
                return None
            return candidatos[0][0], candidatos[0][1]
    except Exception as e:
        logger.error(
            '[CATALOGO] --> Error al buscar alias similar: %s', e,
        )
        raise


#----| Fusionar productos
def fusionar_productos(id_origen: int, id_destino: int) -> Dict[str, int]:
    """Mueve líneas y alias al producto destino y elimina el origen."""
    if id_origen == id_destino:
        raise ValueError('El producto origen y destino deben ser distintos')
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cur:
                cur.execute(
                    'SELECT id_producto FROM kina.Productos WHERE id_producto IN (%s, %s);',
                    (id_origen, id_destino),
                )
                if len(cur.fetchall()) != 2:
                    raise ValueError('No existe alguno de los productos')
                cur.execute(
                    'UPDATE kina.Lineas_Ticket SET id_producto = %s WHERE id_producto = %s;',
                    (id_destino, id_origen),
                )
                lineas = cur.rowcount
                cur.execute('''
                    DELETE FROM kina.Alias_Productos origen
                    WHERE origen.id_producto = %s AND EXISTS (
                        SELECT 1 FROM kina.Alias_Productos destino
                        WHERE destino.id_producto = %s
                            AND destino.id_establecimiento IS NOT DISTINCT FROM origen.id_establecimiento
                            AND destino.alias = origen.alias
                    );
                ''', (id_origen, id_destino))
                cur.execute(
                    'UPDATE kina.Alias_Productos SET id_producto = %s WHERE id_producto = %s;',
                    (id_destino, id_origen),
                )
                alias = cur.rowcount
                cur.execute('DELETE FROM kina.Productos WHERE id_producto = %s;', (id_origen,))
                return {'lineas': lineas, 'alias': alias}
    except Exception as e:
        logger.error('[CATALOGO] --> Error al fusionar productos: %s', e)
        raise


#----| Listar productos pendientes de verificación
def listar_productos_pendientes(limite: int = 50) -> List[Dict[str, Any]]:
    """Devuelve productos sin verificar con el nombre de su categoría.

    Args:
        limite: Número máximo de productos pendientes.
    Returns:
        Lista de diccionarios con los datos del producto y su categoría.
    """
    sql = """
        SELECT p.id_producto, p.nombre_estandar, p.unidad_base,
                c.nombre AS nombre_categoria
        FROM kina.Productos AS p
        LEFT JOIN kina.Categorias AS c ON c.id_categoria = p.id_categoria
        WHERE p.verificado = FALSE
        ORDER BY p.id_producto
        LIMIT %s;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (limite,))
            if cur.description is None:
                return []
            cols = [desc[0] for desc in cur.description]
            return [dict(zip(cols, fila)) for fila in cur.fetchall()]
    except Exception as e:
        logger.error('[CATALOGO] --> Error al listar productos pendientes: %s', e)
        raise


#----| Actualizar categoría de producto
def actualizar_categoria_producto(
        id_producto: int, id_categoria: int) -> bool:
    """Actualiza la categoría de un producto.

    Args:
        id_producto: Identificador del producto.
        id_categoria: Identificador de la nueva categoría.
    Returns:
        True si se actualizó una fila; False si el producto no existe.
    """
    sql = """
        UPDATE kina.Productos
        SET id_categoria = %s
        WHERE id_producto = %s;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (id_categoria, id_producto))
            return cur.rowcount > 0
    except Exception as e:
        logger.error('[CATALOGO] --> Error al actualizar categoría de producto: %s', e)
        raise


#----| Actualizar unidad de producto
def actualizar_unidad_producto(
        id_producto: int, unidad_base: str) -> bool:
    """Actualiza la unidad base si es válida.

    Args:
        id_producto: Identificador del producto.
        unidad_base: Unidad base permitida ('kg', 'l' o 'ud').
    Returns:
        True si se actualizó una fila; False si la unidad no es válida o el
        producto no existe.
    """
    if unidad_base not in ('kg', 'l', 'ud'):
        logger.warning('[CATALOGO] --> Unidad base no válida: %s', unidad_base)
        return False
    sql = """
        UPDATE kina.Productos
        SET unidad_base = %s
        WHERE id_producto = %s;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (unidad_base, id_producto))
            return cur.rowcount > 0
    except Exception as e:
        logger.error('[CATALOGO] --> Error al actualizar unidad de producto: %s', e)
        raise


#----| Marcar producto como verificado
def marcar_producto_verificado(id_producto: int) -> bool:
    """Marca un producto como verificado.

    Args:
        id_producto: Identificador del producto.
    Returns:
        True si se modificó una fila; False en caso contrario.
    """
    sql = """
        UPDATE kina.Productos
        SET verificado = TRUE
        WHERE id_producto = %s;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (id_producto,))
            return cur.rowcount > 0
    except Exception as e:
        logger.error('[CATALOGO] --> Error al verificar producto: %s', e)
        raise


## -- ## -- ## -- ## --| ALIAS|-- ## -- ## -- ## -- ##

#----| Insertar alias de producto
def insertar_alias(id_producto: int, alias: str,
                    id_establecimiento: Optional[int], confianza: float,
                    verificado: bool, origen: str = 'ia',
                    cursor: Optional[Any] = None) -> Optional[int]:
    """Asocia un alias a un producto; si ya existe, devuelve su id_alias.

    Args:
        id_producto: Id del producto.
        alias: Texto del alias.
        id_establecimiento: Id del establecimiento (puede ser None).
        confianza: Nivel de confianza (0‑1).
        verificado: Marca si el alias está verificado.
        origen: Origen del alias ('ia' o 'manual').
        cursor: Cursor opcional para reutilizar transacción.
    Returns:
        int|None: Id del alias insertado o recuperado, None si falla.
    """
    sql_insert = """
        INSERT INTO kina.Alias_Productos (id_producto, alias, id_establecimiento, confianza, verificado, origen)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT DO NOTHING
        RETURNING id_alias;
    """
    sql_select = """
        SELECT id_alias FROM kina.Alias_Productos
        WHERE id_producto = %s AND alias = %s
            AND (id_establecimiento = %s OR (id_establecimiento IS NULL AND %s IS NULL));
    """
    try:
        with _obtener_cursor(cursor) as cur:
            cur.execute(sql_insert, (id_producto, alias, id_establecimiento,
                                        confianza, verificado, origen))
            fila = cur.fetchone()
            if fila is None:
                cur.execute(sql_select, (id_producto, alias,
                                            id_establecimiento, id_establecimiento))
                fila = cur.fetchone()
            if fila is None:
                logger.error('[CATALOGO] --> ID de alias no devuelto')
                raise RuntimeError('Fallo al obtener id alias')
            return fila[0]
    except Exception as e:
        logger.error('[CATALOGO] --> Error al insertar alias: %s', e)
        raise


#----| Buscar producto por alias
def buscar_producto_por_alias_verificado(
        alias: str) -> Optional[Dict[str, Any]]:
    """Busca un alias genérico verificado que apunte a un solo producto.

    Args:
        alias: Texto exacto del alias a buscar.
    Returns:
        Diccionario con el producto y alias, o None si no es inequívoco.
    """
    sql = """
        SELECT ap.id_producto, p.nombre_estandar, ap.id_alias,
               ap.verificado, ap.confianza
        FROM kina.Alias_Productos AS ap
        JOIN kina.Productos AS p ON p.id_producto = ap.id_producto
        WHERE ap.alias = %s AND ap.id_establecimiento IS NULL;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (alias,))
            filas = cur.fetchall()
            productos = {fila[0] for fila in filas}
            verificadas = [fila for fila in filas if fila[3] is True]
            if len(productos) != 1 or not verificadas:
                return None
            fila = min(verificadas, key=lambda elemento: elemento[2])
            return {
                'id_producto': fila[0],
                'nombre_estandar': fila[1],
                'id_alias': fila[2],
            }
    except Exception as e:
        logger.error(
            '[CATALOGO] --> Error al buscar alias verificado: %s', e)
        raise


#----| Buscar producto por alias
def buscar_producto_por_alias(
        alias: str,
        id_establecimiento: Optional[int]) -> Optional[Tuple[int, int]]:
    """Busca el id de producto y el id de alias asociados a un alias.

    Primero intenta un alias específico del establecimiento y, si no
    encuentra nada, busca un alias genérico (id_establecimiento IS NULL).

    Args:
        alias: Texto del alias a buscar.
        id_establecimiento: Id del establecimiento (puede ser None).
    Returns:
        tuple[int, int]|None: Tupla `(id_producto, id_alias)` o None si no
        existe.
    """
    sql_specific = """
        SELECT id_producto, id_alias FROM kina.Alias_Productos
        WHERE alias = %s AND id_establecimiento = %s;
    """
    sql_generic = """
        SELECT id_producto, id_alias FROM kina.Alias_Productos
        WHERE alias = %s AND id_establecimiento IS NULL;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql_specific, (alias, id_establecimiento))
            fila = cur.fetchone()
            if fila:
                return (fila[0], fila[1])
            cur.execute(sql_generic, (alias, ))
            fila = cur.fetchone()
            return (fila[0], fila[1]) if fila else None
    except Exception as e:
        logger.error('[CATALOGO] --> Error al buscar alias: %s', e)
        raise


#----| Listar alias pendientes de verificación
def listar_alias_pendientes(limite: int = 50) -> List[Dict[str, Any]]:
    """Devuelve alias sin verificar con los nombres de producto y establecimiento.

    Args:
        limite: Número máximo de alias pendientes.
    Returns:
        Lista de diccionarios con los datos del alias y sus nombres asociados.
    """
    sql = """
        SELECT ap.id_alias, ap.alias, ap.confianza, p.nombre_estandar,
                e.nombre AS nombre_establecimiento
        FROM kina.Alias_Productos AS ap
        JOIN kina.Productos AS p ON p.id_producto = ap.id_producto
        LEFT JOIN kina.Establecimientos AS e
            ON e.id_establecimiento = ap.id_establecimiento
        WHERE ap.verificado = FALSE
        ORDER BY ap.id_alias
        LIMIT %s;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (limite,))
            if cur.description is None:
                return []
            cols = [desc[0] for desc in cur.description]
            return [dict(zip(cols, fila)) for fila in cur.fetchall()]
    except Exception as e:
        logger.error('[CATALOGO] --> Error al listar alias pendientes: %s', e)
        raise


#----| Marcar alias como verificado
def marcar_alias_verificado(id_alias: int) -> bool:
    """Marca un alias como verificado y registra la fecha de verificación.

    Args:
        id_alias: Identificador del alias.
    Returns:
        True si se modificó una fila; False en caso contrario.
    """
    sql = """
        UPDATE kina.Alias_Productos
        SET verificado = TRUE, fecha_verificacion = NOW()
        WHERE id_alias = %s;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (id_alias,))
            return cur.rowcount > 0
    except Exception as e:
        logger.error('[CATALOGO] --> Error al verificar alias: %s', e)
        raise


#----| Guardar formato de alias
def guardar_formato_alias(id_alias: int, modo: str,
                            cantidad: Optional[float] = None,
                            unidad: Optional[str] = None) -> bool:
    """Guarda el formato fijo o variable asociado a un alias."""
    if modo not in ('fijo', 'variable'):
        logger.warning('[CATALOGO] --> Modo de formato no válido: %s', modo)
        return False
    if modo == 'fijo' and (cantidad is None or unidad is None):
        logger.warning('[CATALOGO] --> El formato fijo requiere cantidad y unidad')
        return False
    if cantidad is not None and cantidad <= 0:
        logger.warning('[CATALOGO] --> Cantidad de formato no válida: %s', cantidad)
        return False
    if unidad is not None and unidad not in ('kg', 'l', 'ud'):
        logger.warning('[CATALOGO] --> Unidad de formato no válida: %s', unidad)
        return False
    sql = """
        UPDATE kina.Alias_Productos
        SET formato_modo = %s, formato_cantidad = %s, formato_unidad = %s
        WHERE id_alias = %s;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (modo, cantidad, unidad, id_alias))
            return cur.rowcount > 0
    except Exception as e:
        logger.error('[CATALOGO] --> Error al guardar formato de alias: %s', e)
        raise


#----| Obtener formato de alias
def obtener_formato_alias(id_alias: int) -> Optional[Dict[str, Any]]:
    """Devuelve el modo, cantidad y unidad configurados para un alias."""
    sql = """
        SELECT formato_modo, formato_cantidad, formato_unidad
        FROM kina.Alias_Productos
        WHERE id_alias = %s;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (id_alias,))
            fila = cur.fetchone()
            if fila is None:
                return None
            if cur.description is None:
                logger.warning(
                    '[CATALOGO] No se obtuvo la descripción del formato del alias %s', id_alias)
                return None
            cols = [desc[0] for desc in cur.description]
            return dict(zip(cols, fila))
    except Exception as e:
        logger.error('[CATALOGO] --> Error al obtener formato de alias: %s', e)
        raise


#----| Obtener última medida de alias
def ultima_medida_alias(id_alias: int) -> Optional[Dict[str, Any]]:
    """Devuelve cantidad_medida y unidad_base de la última línea medida."""
    sql = """
        SELECT lt.cantidad_medida, lt.unidad_base
        FROM kina.Lineas_Ticket lt
        JOIN kina.Transacciones t ON t.id_transaccion = lt.id_transaccion
        WHERE lt.id_alias = %s
            AND lt.cantidad_medida IS NOT NULL
            AND lt.unidad_base IS NOT NULL
        ORDER BY t.fecha_hora DESC, lt.id_linea DESC
        LIMIT 1;
    """
    try:
        with _obtener_cursor() as cur:
            cur.execute(sql, (id_alias,))
            fila = cur.fetchone()
            if fila is None:
                return None
            if cur.description is None:
                logger.warning(
                    '[CATALOGO] No se obtuvo la descripción de la última medida del alias %s',
                                                                                    id_alias)
                return None
            cols = [desc[0] for desc in cur.description]
            return dict(zip(cols, fila))
    except Exception as e:
        logger.error('[CATALOGO] --> Error al obtener última medida de alias: %s', e)
        raise
