"""Entrada de texto de las acciones iniciadas desde el menu."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
import asyncio
import time
from datetime import date
from typing import Any, Optional
#--| Terceros
from telegram import InlineKeyboardMarkup, InlineKeyboardButton, Update
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.bot.handlers.common import CADUCIDAD_ESTADO_SEGUNDOS
from src.bot.handlers.compra import _mostrar_borrador_compra
from src.bot.handlers.precios import _consultar_precio
from src.bot.handlers.pendientes_listas import _mostrar_detalle_pendiente
from src.bot.menu_handlers.estadisticas import (
    _ejecutar_periodo_personalizado,
)
from src.servicios.revision import listar_productos_similares
from src.servicios.precios import (
    _formatear_fecha,
    _formatear_precio,
    precio_mas_barato_por_base,
)
from src.bot.menu_handlers.shared import (
    logger,
    _teclado_volver_menu,
)

CLAVE_BUSQUEDA_PRODUCTO = 'menu_busqueda_producto'


#----| Limpiar los estados de búsqueda y edición del menú
def _limpiar_estados_busqueda(user_data: dict[str, Any]) -> None:
    for clave in (
            'menu_precio',
            'menu_productos',
            CLAVE_BUSQUEDA_PRODUCTO):
        user_data.pop(clave, None)


#----| Detectar si otro flujo interactivo está activo
def _otro_flujo_activo(user_data: dict[str, Any]) -> bool:
    return any(user_data.get(clave) for clave in (
        'compra_manual',
        'medida_actual',
        'pendientes_revision',
    ))


#----| Crear el teclado para volver desde una búsqueda
def _teclado_cancelar_busqueda(token: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(
            '⬅️ Volver',
            callback_data=f'm:busqueda:cancelar:{token}',
        ),
    ]])


#----| Crear el teclado de coincidencias
def _teclado_coincidencias(
        productos: list[dict[str, Any]],
        token: str) -> InlineKeyboardMarkup:
    botones = [[InlineKeyboardButton(
        f"{producto['nombre_estandar']} · {producto['unidad_base']}",
        callback_data=(
            f"m:busqueda:seleccionar:{token}:"
            f"{producto['id_producto']}"
        ),
    )] for producto in productos]
    botones.append([InlineKeyboardButton(
        '⬅️ Volver', callback_data=f'm:busqueda:volver:{token}',
    )])
    return InlineKeyboardMarkup(botones)


#----| Mostrar resultados de búsqueda de productos editables
async def mostrar_resultados_productos(
        context: ContextTypes.DEFAULT_TYPE,
        estado: dict[str, Any],
        productos: list[dict[str, Any]] | None = None) -> None:
    if productos is None:
        productos = await asyncio.to_thread(
            listar_productos_similares,
            str(estado.get('consulta', '')),
            5,
        )
    productos_validos = []
    ids_vistos: set[int] = set()
    for producto in productos:
        id_producto = producto.get('id_producto')
        nombre = producto.get('nombre_estandar')
        unidad = producto.get('unidad_base')
        if (
            isinstance(id_producto, bool)
            or not isinstance(id_producto, int)
            or id_producto in ids_vistos
            or not isinstance(nombre, str)
            or not nombre
            or not isinstance(unidad, str)
            or not unidad
        ):
            continue
        ids_vistos.add(id_producto)
        productos_validos.append({
            'id_producto': id_producto,
            'nombre_estandar': nombre,
            'unidad_base': unidad,
        })
    token = str(time.time_ns())
    estado.update({
        'etapa': 'resultados' if productos_validos else 'esperando',
        'token': token,
        'productos': productos_validos,
        'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
    })
    if productos_validos:
        texto = 'Selecciona el producto que quieres editar:'
        botones = [[InlineKeyboardButton(
            f'{producto["nombre_estandar"]} · {producto["unidad_base"]}',
            callback_data=(
                f'm:product:{token}:{producto["id_producto"]}'
            ),
        )] for producto in productos_validos]
    else:
        texto = 'No encontré productos. Busca otra palabra o vuelve.'
        botones = []
    botones.extend([
        [InlineKeyboardButton(
            '🔎 Buscar otra palabra', callback_data='m:products',
        )],
        [InlineKeyboardButton(
            '‹ Verificación', callback_data='m:verify',
        )],
    ])
    await context.bot.edit_message_text(
        chat_id=estado['chat_id'],
        message_id=estado['message_id'],
        text=texto,
        reply_markup=InlineKeyboardMarkup(botones),
    )


#----| Abrir un producto elegido desde su búsqueda
async def manejar_seleccion_producto_menu(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        dato: str) -> None:
    partes = dato.split(':')
    estado = (
        context.user_data.get('menu_productos')
        if context.user_data is not None else None
    )
    mensaje = query.message
    try:
        token = partes[2]
        id_producto = int(partes[3])
    except (IndexError, ValueError):
        token = ''
        id_producto = -1
    productos = estado.get('productos', []) if isinstance(estado, dict) else []
    vigente = (
        len(partes) == 4
        and isinstance(estado, dict)
        and estado.get('etapa') == 'resultados'
        and estado.get('token') == token
        and float(estado.get('expira_en', 0)) > time.time()
        and mensaje is not None
        and estado.get('chat_id') == mensaje.chat_id
        and estado.get('message_id') == mensaje.message_id
        and any(
            int(producto['id_producto']) == id_producto
            for producto in productos
        )
    )
    if not vigente:
        await query.edit_message_text(
            'Esta búsqueda ya no está activa. Vuelve a abrir Editar productos.',
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    '‹ Verificación', callback_data='m:verify',
                ),
            ]]),
        )
        return
    context.user_data['pendientes_revision'] = {
        'origen': 'menu_productos',
    }
    await _mostrar_detalle_pendiente(
        query, context, 'producto', id_producto, 0,
    )


#----| Obtener el texto de entrada de una búsqueda
def _texto_pedir_producto(tipo: str) -> str:
    if tipo == 'barato':
        return 'Escribe el producto para consultar el último precio registrado:'
    return 'Escribe el nombre del producto que quieres buscar:'


#----| Editar el mensaje asociado a la búsqueda
async def _editar_busqueda(
        context: ContextTypes.DEFAULT_TYPE,
        estado: dict[str, Any],
        texto: str,
        teclado: InlineKeyboardMarkup) -> None:
    await context.bot.edit_message_text(
        chat_id=estado['chat_id'],
        message_id=estado['message_id'],
        text=texto,
        reply_markup=teclado,
    )


#----| Iniciar una búsqueda desde el menú de estadísticas
async def _iniciar_busqueda_producto(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        tipo: str) -> None:
    if context.user_data is None or query.message is None:
        return
    _limpiar_estados_busqueda(context.user_data)
    token = str(time.time_ns())
    estado: dict[str, Any] = {
        'tipo': tipo,
        'origen': 'estadisticas',
        'etapa': 'esperando',
        'token': token,
        'chat_id': query.message.chat_id,
        'message_id': query.message.message_id,
        'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
    }
    context.user_data[CLAVE_BUSQUEDA_PRODUCTO] = estado
    await query.edit_message_text(
        _texto_pedir_producto(tipo),
        reply_markup=_teclado_cancelar_busqueda(token),
    )


#----| Mostrar coincidencias de la búsqueda
async def _mostrar_coincidencias(
        context: ContextTypes.DEFAULT_TYPE,
        estado: dict[str, Any],
        texto: str) -> None:
    resultados = await asyncio.to_thread(
        listar_productos_similares, texto, 5,
    )
    productos: list[dict[str, Any]] = []
    ids_vistos: set[int] = set()
    for resultado in resultados[:5]:
        id_producto = resultado.get('id_producto')
        nombre_estandar = resultado.get('nombre_estandar')
        unidad_base = resultado.get('unidad_base')
        if (isinstance(id_producto, bool)
                or not isinstance(id_producto, int)
                or id_producto in ids_vistos
                or not isinstance(nombre_estandar, str)
                or not nombre_estandar
                or not isinstance(unidad_base, str)
                or not unidad_base):
            continue
        ids_vistos.add(id_producto)
        productos.append({
            'id_producto': id_producto,
            'nombre_estandar': nombre_estandar,
            'unidad_base': unidad_base,
        })

    token = str(time.time_ns())
    estado.update({
        'token': token,
        'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
        'consulta': texto,
        'resultados': productos,
        'etapa': 'resultados' if productos else 'esperando',
    })
    if productos:
        mensaje = 'Selecciona el producto:'
        teclado = _teclado_coincidencias(productos, token)
    else:
        mensaje = (
            f'No hay coincidencias para «{texto}». '
            'Escribe otro nombre para buscar.'
        )
        teclado = _teclado_cancelar_busqueda(token)
    await _editar_busqueda(context, estado, mensaje, teclado)


#----| Iniciar el comando de búsqueda de productos
async def cmd_buscar_producto(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID
            or update.message is None
            or context.user_data is None):
        return
    _limpiar_estados_busqueda(context.user_data)
    argumentos = getattr(context, 'args', None) or []
    consulta = ' '.join(argumentos).strip()
    token = str(time.time_ns())
    mensaje = await update.message.reply_text(
        'Buscando productos...' if consulta else _texto_pedir_producto('producto'),
        reply_markup=_teclado_cancelar_busqueda(token),
    )
    estado: dict[str, Any] = {
        'tipo': 'producto',
        'origen': 'comando',
        'etapa': 'esperando',
        'token': token,
        'chat_id': mensaje.chat_id,
        'message_id': mensaje.message_id,
        'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
    }
    context.user_data[CLAVE_BUSQUEDA_PRODUCTO] = estado
    if consulta:
        await _mostrar_coincidencias(context, estado, consulta)


#----| Renderizar el producto seleccionado
async def _mostrar_producto_seleccionado(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        estado: dict[str, Any],
        producto: dict[str, Any]) -> None:
    texto = (
        f"Producto: {producto['nombre_estandar']}\n"
        f"Unidad base: {producto['unidad_base']}"
    )
    if estado['tipo'] == 'barato':
        precio = await asyncio.to_thread(
            precio_mas_barato_por_base,
            producto['id_producto'],
            producto['unidad_base'],
        )
        if precio is None:
            texto += '\nNo hay precios comparables para este producto.'
        else:
            texto += (
                f"\n💸 Más barato: {precio['establecimiento']} · "
                f"{_formatear_precio(precio['precio_por_base'])} "
                f"€/{producto['unidad_base']} · "
                f"{_formatear_fecha(precio['fecha_hora'])}"
                '\nÚltimo precio registrado por tienda; no son ofertas actuales.'
            )

    estado['etapa'] = 'seleccionado'
    estado['expira_en'] = time.time() + CADUCIDAD_ESTADO_SEGUNDOS
    await query.edit_message_text(
        texto,
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton(
                '⬅️ Volver',
                callback_data=f"m:busqueda:volver:{estado['token']}",
            ),
        ]]),
    )


#----| Validar y atender los botones de búsqueda
async def manejar_callback_busqueda(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        dato: str) -> Optional[str]:
    partes = dato.split(':')
    if len(partes) not in (4, 5):
        await query.answer(
            'Esta búsqueda ya no está disponible.', show_alert=True,
        )
        return None
    accion = partes[2]
    token = partes[3]
    user_data = context.user_data
    estado = (
        user_data.get(CLAVE_BUSQUEDA_PRODUCTO)
        if user_data is not None else None
    )
    mensaje = query.message
    if (not isinstance(estado, dict)
            or estado.get('token') != token
            or mensaje is None
            or estado.get('chat_id') != mensaje.chat_id
            or estado.get('message_id') != mensaje.message_id):
        await query.answer(
            'Esta búsqueda ya no está disponible.', show_alert=True,
        )
        return None
    if float(estado.get('expira_en', 0)) <= time.time():
        if user_data is not None:
            user_data.pop(CLAVE_BUSQUEDA_PRODUCTO, None)
        await query.answer('Esta búsqueda ha caducado.', show_alert=True)
        return None

    if accion == 'cancelar' and len(partes) == 4:
        if estado.get('etapa') != 'esperando':
            await query.answer(
                'Esta búsqueda ya no está disponible.', show_alert=True,
            )
            return None
        await query.answer()
        user_data.pop(CLAVE_BUSQUEDA_PRODUCTO, None)
        return str(estado.get('origen'))

    if accion == 'volver' and len(partes) == 4:
        etapa = estado.get('etapa')
        if etapa == 'resultados':
            estado['etapa'] = 'esperando'
            estado['resultados'] = []
            estado['token'] = str(time.time_ns())
            estado['expira_en'] = time.time() + CADUCIDAD_ESTADO_SEGUNDOS
            await query.answer()
            await query.edit_message_text(
                _texto_pedir_producto(str(estado.get('tipo'))),
                reply_markup=_teclado_cancelar_busqueda(estado['token']),
            )
            return None
        if etapa == 'seleccionado':
            productos = estado.get('resultados', [])
            if not productos:
                await query.answer(
                    'Esta búsqueda ya no está disponible.', show_alert=True,
                )
                return None
            estado['etapa'] = 'resultados'
            estado['token'] = str(time.time_ns())
            estado['expira_en'] = time.time() + CADUCIDAD_ESTADO_SEGUNDOS
            await query.answer()
            await query.edit_message_text(
                'Selecciona el producto:',
                reply_markup=_teclado_coincidencias(
                    productos, estado['token'],
                ),
            )
            return None
        await query.answer(
            'Esta búsqueda ya no está disponible.', show_alert=True,
        )
        return None

    if accion != 'seleccionar' or len(partes) != 5:
        await query.answer(
            'Esta búsqueda ya no está disponible.', show_alert=True,
        )
        return None
    if estado.get('etapa') != 'resultados':
        await query.answer(
            'Esta búsqueda ya no está disponible.', show_alert=True,
        )
        return None
    try:
        id_producto = int(partes[4])
    except ValueError:
        await query.answer(
            'Esta búsqueda ya no está disponible.', show_alert=True,
        )
        return None
    productos = estado.get('resultados', [])
    producto = next(
        (fila for fila in productos
         if fila.get('id_producto') == id_producto),
        None,
    )
    if producto is None:
        await query.answer(
            'Esta búsqueda ya no está disponible.', show_alert=True,
        )
        return None

    await query.answer()
    await _mostrar_producto_seleccionado(
        query, context, estado, producto,
    )
    return None
#----| Procesar texto de una acción del menú
async def manejar_texto_menu(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Completa la consulta iniciada desde el menú."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID
            or update.message is None):
        return
    if context.user_data is None:
        return
    user_data = context.user_data
    clave_estado = (
        'menu_compra' if user_data.get('menu_compra')
        else 'menu_precio' if user_data.get('menu_precio')
        else 'menu_periodo' if user_data.get('menu_periodo')
        else 'menu_productos' if user_data.get('menu_productos') else None
    )
    estado_busqueda = user_data.get(CLAVE_BUSQUEDA_PRODUCTO)
    if (clave_estado is None
            and not _otro_flujo_activo(user_data)
            and isinstance(estado_busqueda, dict)
            and estado_busqueda.get('etapa') == 'esperando'
            and estado_busqueda.get('chat_id') == update.message.chat_id):
        clave_estado = CLAVE_BUSQUEDA_PRODUCTO
    estado = user_data.get(clave_estado) if clave_estado else None
    if not estado or not isinstance(estado, dict):
        return
    if float(estado.get('expira_en', 0)) <= time.time():
        user_data.pop(clave_estado, None)
        mensaje = (
            'La búsqueda caducó. Inicia una nueva búsqueda.'
            if clave_estado == CLAVE_BUSQUEDA_PRODUCTO
            else 'La consulta caducó. Vuelve al menú para empezar de nuevo.'
        )
        await update.message.reply_text(mensaje)
        return
    texto = (update.message.text or '').strip()
    if not texto:
        mensaje = (
            _texto_pedir_producto(str(estado.get('tipo')))
            if clave_estado == CLAVE_BUSQUEDA_PRODUCTO
            else 'Escribe un texto para continuar.'
        )
        await update.message.reply_text(mensaje)
        return
    try:
        if clave_estado == CLAVE_BUSQUEDA_PRODUCTO:
            await _mostrar_coincidencias(context, estado, texto)
            return
        if clave_estado == 'menu_compra':
            from src.servicios.compra_manual import interpretar_compra, resolver_borrador

            borrador = await asyncio.to_thread(interpretar_compra, texto, date.today())
            resuelto = await asyncio.to_thread(resolver_borrador, borrador)
            estado_compra = {
                'borrador': resuelto or borrador,
                'token': str(time.time_ns()),
                'chat_id': estado['chat_id'],
                'message_id': estado['message_id'],
                'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
                'stage': 'preview',
            }
            user_data['compra_manual'] = estado_compra
            user_data.pop('menu_compra', None)
            await _mostrar_borrador_compra(context, estado_compra)
            return
        if clave_estado == 'menu_precio':
            resultado = await _consultar_precio(texto)
            teclado = InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    '‹ Estadísticas', callback_data='m:stats',
                ),
            ]])
        elif clave_estado == 'menu_periodo':
            try:
                meses = int(texto)
                if meses <= 0:
                    raise ValueError
            except ValueError:
                await context.bot.edit_message_text(
                    chat_id=estado['chat_id'],
                    message_id=estado['message_id'],
                    text='Escribe un número entero de meses mayor que cero.',
                    reply_markup=InlineKeyboardMarkup([[
                        InlineKeyboardButton(
                            '‹ Periodos',
                            callback_data=(
                                'm:periodo:back:'
                                f'{estado["informe"]}'
                            ),
                        ),
                    ]]),
                )
                return
            await _ejecutar_periodo_personalizado(
                context, estado, meses,
            )
            user_data.pop(clave_estado, None)
            return
        if clave_estado == 'menu_productos':
            productos = await asyncio.to_thread(
                listar_productos_similares, texto, 5,
            )
            estado['consulta'] = texto
            await mostrar_resultados_productos(
                context, estado, productos,
            )
            return
        elif clave_estado != 'menu_precio':
            resultado = await _consultar_precio(texto)
            teclado = _teclado_volver_menu([])
        await context.bot.edit_message_text(
            chat_id=estado['chat_id'],
            message_id=estado['message_id'],
            text=resultado,
            reply_markup=teclado,
        )
        user_data.pop(clave_estado, None)
    except Exception:
        logger.exception('No se pudo consultar el precio desde el menú')
        mensaje = (
            'No se pudo buscar el producto.'
            if clave_estado in (CLAVE_BUSQUEDA_PRODUCTO, 'menu_productos')
            else 'No se pudo completar la consulta.'
        )
        await update.message.reply_text(mensaje)
