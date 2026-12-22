"""Listas, tarjetas y comandos de pendientes."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
import asyncio
import time
from decimal import Decimal
from typing import Optional, Any
#--| Terceros
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.bot.formateo import (
    lista_pendientes_con_ids,
    texto_tarjeta_sin_medida,
    lista_lineas_sin_medida as formatear_lista_lineas_sin_medida,
)
from src.database.conexdb import gestionar_conexion
from src.database.catalogo import (
    obtener_formato_alias,
    ultima_medida_alias,
    listar_alias_pendientes,
    listar_productos_pendientes,
)
from src.database.transacciones import (
    listar_lineas_sin_medida_todas,
    recalcular_lineas_alias,
    obtener_linea_sin_medida,
)
from src.servicios.revision import marcar_verificado, obtener_detalle_pendiente
from src.bot.handlers.common import (
    CADUCIDAD_ESTADO_SEGUNDOS,
    logger,
)
from src.bot.handlers.common import (
    _editar_mensaje_seguro,
    _limpiar_espera_nombre,
    _obtener_user_data,
)



#----| Obtener una página de pendientes
async def _obtener_pendientes_pagina(
        pagina: int, tipo: str = 'alias') -> tuple[list[dict[str, Any]], int, bool]:
    """Obtiene una página de una sola lista de pendientes."""
    if tipo not in ('alias', 'producto'):
        raise ValueError(f'Tipo de pendiente no válido: {tipo}')
    pagina_actual: int = max(0, pagina)
    while True:
        listar = (listar_alias_pendientes if tipo == 'alias'
                  else listar_productos_pendientes)
        filas = await asyncio.to_thread(listar, (pagina_actual * 10) + 11)
        for fila in filas:
            fila['tipo'] = tipo
        if tipo == 'alias':
            for fila in filas:
                detalle = await asyncio.to_thread(
                    obtener_detalle_pendiente, 'alias', int(fila['id_alias']),
                )
                if detalle is not None:
                    fila['unidad_base'] = detalle.get('unidad_base')
        inicio = pagina_actual * 10
        #Así se consulta un elemento extra para saber si debe mostrarse "Siguiente".
        hay_siguiente: bool = len(filas) > inicio + 10
        filas_pagina: list[dict[str, Any]] = filas[inicio:inicio + 10]
        if filas_pagina or pagina_actual == 0:
            return filas_pagina, pagina_actual, hay_siguiente
        #Así una página que quedó vacía al cambiar los datos retrocede a la última válida.
        pagina_actual -= 1


#----| Construir el teclado de navegación de pendientes
def _teclado_pendientes(
        filas: list[dict[str, Any]],
        pagina: int,
        hay_siguiente: bool = False,
        tipo: str = 'alias') -> InlineKeyboardMarkup:
    """Construye el teclado numerado y los controles de paginación."""
    botones: list[list[InlineKeyboardButton]] = []
    for inicio in range(0, len(filas), 5):
        botones.append([
            InlineKeyboardButton(
                str(indice + 1),
                callback_data=f'v:{tipo}:{pagina}:{indice + 1}',
            )
            for indice in range(inicio, min(inicio + 5, len(filas)))
        ])
    botones.append([
        InlineKeyboardButton(
            '✅ Todos correctos', callback_data=f'ok:{tipo}:{pagina}',
        ),
    ])
    fila_paginacion: list[InlineKeyboardButton] = []
    if pagina > 0:
        fila_paginacion.append(
            InlineKeyboardButton('‹ Anterior', callback_data=f'p:{tipo}:{pagina - 1}'),
        )
    if hay_siguiente:
        fila_paginacion.append(
            InlineKeyboardButton('Siguiente ›', callback_data=f'p:{tipo}:{pagina + 1}'),
        )
    if fila_paginacion:
        botones.append(fila_paginacion)
    botones.append([InlineKeyboardButton('‹ Menú', callback_data='m:home')])
    return InlineKeyboardMarkup(botones)


#----| Mostrar una página de pendientes
async def _mostrar_lista_pendientes(
        query: Any, pagina: int, tipo: str = 'alias') -> None:
    """Edita el mensaje actual con la página solicitada."""
    filas, pagina_actual, hay_siguiente = await _obtener_pendientes_pagina(
        pagina, tipo,
    )
    if not filas:
        await _editar_mensaje_seguro(query, 'No hay pendientes 🎉', InlineKeyboardMarkup([[InlineKeyboardButton('‹ Menú', callback_data='m:home')]]))
        return
    texto = lista_pendientes_con_ids(filas, pagina_actual)[0]
    await _editar_mensaje_seguro(
        query,
        texto,
        _teclado_pendientes(filas, pagina_actual, hay_siguiente, tipo),
    )


#----| Obtener una página de líneas sin medida
async def _obtener_pagina_sin_medida(
        pagina: int) -> tuple[list[dict[str, Any]], int, bool]:
    pagina = max(0, pagina)
    while True:
        filas = await asyncio.to_thread(
            listar_lineas_sin_medida_todas, pagina * 5, 6,
        )
        pagina_filas = filas[:5]
        if pagina_filas or pagina == 0:
            #Así el sexto registro indica si existe otra página sin cargarla completa.
            return pagina_filas, pagina, len(filas) > 5
        #Así se evita enseñar una página vacía si se resolvieron líneas recientemente.
        pagina -= 1


#----| Mostrar la lista de líneas sin medida
async def _mostrar_lista_sin_medida(
        query: Any, context: ContextTypes.DEFAULT_TYPE, pagina: int = 0) -> None:
    filas, pagina_actual, hay_siguiente = await _obtener_pagina_sin_medida(pagina)
    if not filas:
        await _editar_mensaje_seguro(query, 'No hay líneas pendientes de medida.', InlineKeyboardMarkup([[InlineKeyboardButton('‹ Menú', callback_data='m:home')]]))
        return
    botones = [[InlineKeyboardButton(
        f"{fila.get('nombre_original_ticket') or 'Línea'} · "
        f"{fila.get('nombre_producto') or 'Sin producto'}",
        callback_data=f"sm:line:{fila['id_linea']}",
    )] for fila in filas]
    nav = []
    if pagina_actual > 0:
        nav.append(InlineKeyboardButton(
            '‹ Anterior', callback_data=f'sm:list:{pagina_actual - 1}',
        ))
    if hay_siguiente:
        nav.append(InlineKeyboardButton(
            'Siguiente ›', callback_data=f'sm:list:{pagina_actual + 1}',
        ))
    if nav:
        botones.append(nav)
    botones.append([InlineKeyboardButton('‹ Menú', callback_data='m:home')])
    await _editar_mensaje_seguro(
        query, formatear_lista_lineas_sin_medida(filas, pagina_actual),
        InlineKeyboardMarkup(botones),
    )
    #Así el callback de volver puede recuperar la página y el flujo caduca solo.
    _obtener_user_data(context)['sin_medida_lista'] = {
        'pagina': pagina_actual,
        'chat_id': query.message.chat_id,
        'message_id': query.message.message_id,
        'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
    }


#----| Mostrar la tarjeta de una línea sin medida
async def _mostrar_tarjeta_sin_medida(
        query: Any, id_linea: int, pagina: int, nota: Optional[str] = None) -> None:
    fila = await asyncio.to_thread(obtener_linea_sin_medida, id_linea)
    if fila is None:
        await _editar_mensaje_seguro(query, 'La línea ya no está pendiente de medida.')
        return
    texto = texto_tarjeta_sin_medida(fila)
    if nota:
        texto = f'{nota}\n\n{texto}'
    id_producto = fila.get('id_producto')
    unidad_base = fila.get('unidad_base_producto')
    if id_producto and unidad_base in ('kg', 'l', 'ud'):
        botones = [[InlineKeyboardButton(
            '✏️ Escribir medida', callback_data=f"sm:new:{id_linea}",
        )]]
    else:
        texto = (
            f'{texto}\n\nNo hay un producto vinculado; clasifica la línea '
            'antes de registrar una medida.'
        )
        botones = []
    id_alias = fila.get('id_alias')
    ultima = (
        await asyncio.to_thread(ultima_medida_alias, int(id_alias))
        if id_alias is not None and id_producto else None
    )
    if ultima and ultima.get('unidad_base') == unidad_base:
        cantidad = _formatear_cantidad(ultima['cantidad_medida'])
        unidad = str(ultima['unidad_base'])
        botones.append([InlineKeyboardButton(
            f'↩️ Usar anterior ({cantidad} {unidad})',
            callback_data=f'sm:prev:{id_linea}',
        )])
    botones.extend([
        [InlineKeyboardButton(
            '🗑 No volver a pedir', callback_data=f'sm:skip:{id_linea}',
        )],
        [
            InlineKeyboardButton('🏠 Menú', callback_data='m:home'),
            InlineKeyboardButton(
                '‹ Volver', callback_data=f'sm:list:{pagina}',
            ),
        ],
    ])
    await _editar_mensaje_seguro(
        query, texto, InlineKeyboardMarkup(botones),
    )


#----| Abrir una lista de pendientes
async def abrir_pendientes(destino: Any, tipo: str, pagina: int = 0) -> None:
    """Abre una lista en un mensaje nuevo o edita el mensaje de un callback."""
    filas, pagina_actual, hay_siguiente = await _obtener_pendientes_pagina(
        pagina, tipo,
    )
    texto = lista_pendientes_con_ids(filas, pagina_actual)[0]
    teclado = (_teclado_pendientes(filas, pagina_actual, hay_siguiente, tipo)
               if filas else InlineKeyboardMarkup([[InlineKeyboardButton('‹ Menú', callback_data='m:home')]]))
    if hasattr(destino, 'edit_message_text'):
        await _editar_mensaje_seguro(destino, texto, teclado)
    else:
        await destino.reply_text(texto, reply_markup=teclado)


#----| Formatear el detalle de un pendiente
def _texto_detalle_pendiente(
        detalle: dict[str, Any],
        formato: Optional[dict[str, Any]] = None) -> str:
    """Formatea el producto y los datos actuales para su revisión."""
    nombre_producto: str = str(detalle.get('nombre_estandar') or 'Sin producto')
    categoria: str = str(detalle.get('nombre_categoria') or 'Sin categoría')
    unidad: str = str(detalle.get('unidad_base') or 'Sin unidad')
    if detalle.get('alias'):
        modo = formato.get('formato_modo') if formato else None
        if formato is not None and modo == 'fijo':
            formato_texto = (
                f"Fijo - {_formatear_cantidad(formato.get('formato_cantidad'))} "
                f"{formato.get('formato_unidad')} por unidad"
            )
        elif modo == 'variable':
            formato_texto = 'Variable (se pregunta en cada ticket)'
        elif unidad in ('kg', 'l'):
            formato_texto = 'Falta (Sin él no se calcula el €/kg o €/l)'
        else:
            formato_texto = 'Sin formato'
        return (
            f"🏷️ Alias: {detalle['alias']}\n"
            f'🍎 Producto: {nombre_producto}\n'
            f'📦 Categoría: {categoria}\n'
            f'📏 Unidad base: {unidad}\n'
            f'🧃 Formato Envase: {formato_texto}'
        )
    return (
        f'🏷️ Producto: {nombre_producto}\n'
        f'📦 Categoría: {categoria} · Unidad base: {unidad}'
    )


#----| Formatear una cantidad
def _formatear_cantidad(valor: Any) -> str:
    """Formatea una cantidad visible con coma decimal y sin ceros finales."""
    cantidad: str = format(Decimal(str(valor)).normalize(), 'f')
    if '.' in cantidad:
        cantidad = cantidad.rstrip('0').rstrip('.')
    return cantidad.replace('.', ',')


#----| Construir el teclado de detalle de un pendiente
def _teclado_detalle(
        tipo: str = 'producto',
        id_item: Optional[int] = None,
        verificado: bool = False) -> InlineKeyboardMarkup:
    """Construye las acciones de un pendiente."""
    accion = ('✏️ Renombrar' if tipo == 'producto'
              else '🍎 Cambiar producto')
    callback = 'd:rename_product' if tipo == 'producto' else 'd:product'
    filas = []
    if tipo != 'producto' or not verificado:
        filas.append([InlineKeyboardButton(
            '✅ Correcto', callback_data='d:ok',
        )])
    filas.extend([
        [InlineKeyboardButton(accion, callback_data=callback)],
        [
            InlineKeyboardButton('Categoría', callback_data='d:category'),
            InlineKeyboardButton('Unidad', callback_data='d:unit'),
        ],
    ])
    if tipo == 'alias':
        filas.insert(2, [InlineKeyboardButton(
            '✏️ Renombrar producto', callback_data='d:rename_product',
        )])
    if tipo == 'alias' and id_item is not None:
        filas.append([InlineKeyboardButton(
            '📏 Formato', callback_data=f'fmt:open:{id_item}',
        )])
    if tipo == 'producto':
        filas.append([InlineKeyboardButton('🔀 Fusionar en otro…', callback_data='d:merge')])
    filas.append([
        InlineKeyboardButton('🏠 Menú', callback_data='m:home'),
        InlineKeyboardButton('⬅️ Volver', callback_data='d:list'),
    ])
    return InlineKeyboardMarkup(filas)


#----| Consultar si un producto está verificado
def _producto_verificado(id_producto: int) -> bool:
    """Consulta si un producto está marcado como verificado."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(
                'SELECT verificado FROM kina.productos WHERE id_producto = %s;',
                (id_producto,),
            )
            fila = cursor.fetchone()
            return bool(fila and fila[0])


#----| Mostrar el detalle de un pendiente
async def _mostrar_detalle_pendiente(
        query: Any,
        context: ContextTypes.DEFAULT_TYPE,
        tipo: str,
        id_item: int,
        pagina: int) -> None:
    """Carga el detalle actualizado y lo muestra en el mismo mensaje."""
    if query.message is None:
        return
    detalle = await asyncio.to_thread(
        obtener_detalle_pendiente, tipo, id_item,
    )
    if detalle is None:
        raise LookupError(f'No se encontró {tipo} {id_item}')
    verificado = (
        await asyncio.to_thread(
            _producto_verificado, int(detalle['id_producto']),
        )
        if tipo == 'producto' else False
    )
    formato = (
        await asyncio.to_thread(obtener_formato_alias, id_item)
        if tipo == 'alias' else None
    )
    user_data = _obtener_user_data(context)
    #Así el flujo puede volver al mensaje y a la página desde la que se abrió.
    user_data['pendientes_revision'] = {
        'stage': 'detail',
        'tipo': tipo,
        'id_item': id_item,
        'id_producto': detalle['id_producto'],
        'pagina': pagina,
        'chat_id': query.message.chat_id,
        'message_id': query.message.message_id,
        'expira_en': time.time() + CADUCIDAD_ESTADO_SEGUNDOS,
    }
    await _editar_mensaje_seguro(
        query,
        _texto_detalle_pendiente(detalle, formato),
        _teclado_detalle(tipo, id_item, verificado),
    )


#----| Editar el mensaje asociado a una revisión
async def _editar_mensaje_revision(
        context: ContextTypes.DEFAULT_TYPE,
        estado: dict[str, Any],
        texto: str,
        teclado: Optional[InlineKeyboardMarkup] = None) -> None:
    """Edita el mensaje que inició el flujo de revisión."""
    await _editar_mensaje_seguro(
        context.bot,
        texto,
        teclado,
        chat_id=estado['chat_id'],
        message_id=estado['message_id'],
    )


#----| Marcar una fila como verificada
async def _marcar_fila_verificada(fila: dict[str, Any]) -> None:
    """Marca la fila y, para alias, también el producto asociado."""
    tipo: str = str(fila['tipo'])
    id_item: int = int(fila['id_alias'] if tipo == 'alias'
                        else fila['id_producto'])
    detalle = None
    if tipo == 'alias':
        detalle = await asyncio.to_thread(
            obtener_detalle_pendiente, tipo, id_item,
        )
        if detalle is None:
            raise LookupError(f'No se encontró alias {id_item}')
    marcado: bool = await asyncio.to_thread(
        marcar_verificado, tipo, id_item,
    )
    if not marcado and tipo != 'producto':
        raise LookupError(f'No se pudo verificar {tipo} {id_item}')
    if detalle is not None:
        await asyncio.to_thread(
            marcar_verificado, 'producto', int(detalle['id_producto']),
        )
        await asyncio.to_thread(recalcular_lineas_alias, id_item)


#----| Mostrar las listas de pendientes disponibles
async def cmd_pendientes(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Muestra los pendientes de verificación con paginación inline."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    try:
        await update.message.reply_text(
            '¿Qué pendientes quieres revisar?',
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton('🏷️ Alias', callback_data='pend:alias:0'),
                InlineKeyboardButton(
                    '📦 Productos', callback_data='pend:producto:0',
                ),
            ], [InlineKeyboardButton(
                '📏 Sin medida', callback_data='sm:list:0',
            )]]),
        )
    except Exception:
        logger.exception('[BOT] Error al listar pendientes de verificación')
        await update.message.reply_text(
            'No se pudieron consultar los pendientes de verificación.'
        )


#----| Marcar un pendiente como verificado
async def cmd_verificado(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Marca un alias o producto como verificado."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    _limpiar_espera_nombre(context)
    mensaje_uso: str = 'Uso: /verificado alias 123 o /verificado producto 45'
    args = context.args or []
    if len(args) != 2 or args[0] not in ('alias', 'producto'):
        await update.message.reply_text(mensaje_uso)
        return
    try:
        id_item: int = int(args[1])
        if id_item <= 0:
            raise ValueError('El identificador debe ser positivo')
    except ValueError:
        await update.message.reply_text(mensaje_uso)
        return
    try:
        verificado: bool = await asyncio.to_thread(
            marcar_verificado, args[0], id_item,
        )
        if verificado and args[0] == 'alias':
            await asyncio.to_thread(recalcular_lineas_alias, id_item)
        if verificado:
            await update.message.reply_text(
                f'{args[0].capitalize()} {id_item} marcado como verificado.'
            )
        else:
            await update.message.reply_text(
                f'No se encontró {args[0]} {id_item}.'
            )
    except Exception:
        logger.exception('[BOT] Error al marcar elemento como verificado')
        await update.message.reply_text(
            'No se pudo marcar el elemento como verificado.'
        )
