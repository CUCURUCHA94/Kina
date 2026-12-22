"""Acciones inline para revisar pendientes."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
import asyncio
import logging
from typing import Any
#--| Terceros
from telegram import InlineKeyboardMarkup, InlineKeyboardButton, Update
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.database.catalogo import fusionar_categorias, fusionar_productos
from src.database.transacciones import recalcular_lineas_alias
from src.servicios.pendientes import reasignar_alias, crear_producto_revision
from src.servicios.revision import (
    listar_productos_similares,
    listar_categorias,
    crear_categoria,
    actualizar_unidad_producto,
    obtener_detalle_pendiente,
    actualizar_categoria_producto,
)
from src.bot.handlers.tickets import (
    _conteos_producto,
)
from src.bot.handlers.common import (
    _editar_mensaje_seguro,
    _estado_caducado,
    _obtener_user_data,
    _renovar_estado,
)
from src.bot.handlers.compra import (
    _manejar_callback_compra,
    _manejar_callback_formato,
    _manejar_callback_medida,
    _manejar_callback_sin_medida,
)
from src.bot.handlers.pendientes_listas import (
    _marcar_fila_verificada,
    _mostrar_detalle_pendiente,
    _mostrar_lista_pendientes,
    _obtener_pendientes_pagina,
    abrir_pendientes,
)
from src.bot.menu_handlers.texto import mostrar_resultados_productos
from src.utils.logger import logger_personalizado


#----| Logger personalizado
logger: logging.Logger = logger_personalizado(
    'bot-pendientes-callbacks',
    'pendientes_callbacks.log',
)


## -- ## -- ## -- ## --| FUNCIONES AUXILIARES |-- ## -- ## -- ## -- ##
#----| Reasignar un alias y recalcular sus líneas
def _reasignar_alias_y_recalcular(
        id_alias: int, id_producto: int) -> dict[str, Any]:
    resultado = reasignar_alias(id_alias, id_producto)
    recalcular_lineas_alias(id_alias)
    return resultado


## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Gestionar callbacks de pendientes
async def manejar_callback_pendientes(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Gestiona la navegación y revisión inline de pendientes."""
    query = update.callback_query
    if query is None:
        return
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        await query.answer()
        return

    user_data = _obtener_user_data(context)
    dato: str = query.data or ''
    #Así el prefijo enruta cada callback a su flujo y conserva estados separados.
    if dato.startswith('sm:'):
        try:
            await _manejar_callback_sin_medida(
                query, context, dato.split(':'),
            )
        except Exception:
            logger.exception('[BOT] Error al gestionar una línea sin medida')
            await _editar_mensaje_seguro(
                query, 'No se pudo completar la acción de medida.',
            )
        return
    if dato.startswith(('buy:', 'fmt:', 'med:')):
        try:
            if dato.startswith('buy:'):
                await _manejar_callback_compra(
                    query, context, dato.split(':'),
                )
            elif dato.startswith('fmt:'):
                await _manejar_callback_formato(
                    query, context, dato.split(':'),
                )
            else:
                await _manejar_callback_medida(
                    query, context, dato.split(':'),
                )
        except Exception:
            logger.exception('[BOT] Error al gestionar una acción interactiva')
            try:
                await _editar_mensaje_seguro(
                    query,
                    'No se pudo completar la acción. Inténtalo de nuevo.',
                )
            except Exception:
                logger.exception(
                    '[BOT] No se pudo mostrar el error de la acción',
                )
        return
    if dato.startswith(('d:', 'cat:', 'unit:', 'prod:')):
        #Así solo las acciones de una tarjeta requieren una revisión activa.
        estado_actual: dict[str, Any] = user_data.get(
            'pendientes_revision', {},
        )
        if _estado_caducado(estado_actual):
            user_data.pop('pendientes_revision', None)
            await query.answer(
                'La ficha caducó. Vuelve a abrir Verificación.',
                show_alert=True,
            )
            return
        if (
            estado_actual.get('chat_id') is not None
            and estado_actual.get('message_id') is not None
            and (
                estado_actual['chat_id'] != query.message.chat_id
                or estado_actual['message_id'] != query.message.message_id
            )
        ):
            await query.answer(
                'Esta ficha ya no está activa. Abre de nuevo el pendiente.',
                show_alert=True,
            )
            return
    await query.answer()

    try:
        if dato.startswith('pend:'):
            _, tipo_lista, pagina_txt = dato.split(':')
            await abrir_pendientes(query, tipo_lista, int(pagina_txt))
            return
        if dato.startswith('p:'):
            partes = dato.split(':')
            if len(partes) == 3:
                _, tipo_lista, pagina_txt = partes
            else:
                _, pagina_txt = partes
                tipo_lista = 'alias'
            await _mostrar_lista_pendientes(
                query, int(pagina_txt), tipo_lista,
            )
            return
        if dato.startswith('v:'):
            partes = dato.split(':')
            if len(partes) == 4:
                _, tipo_lista, pagina_txt, numero_txt = partes
            else:
                _, pagina_txt, numero_txt = partes
                tipo_lista = 'alias'
            pagina: int = int(pagina_txt)
            filas, pagina_actual, _ = await _obtener_pendientes_pagina(
                pagina, tipo_lista,
            )
            numero: int = int(numero_txt)
            if numero < 1 or numero > len(filas):
                await _mostrar_lista_pendientes(query, pagina_actual, tipo_lista)
                return
            fila: dict[str, Any] = filas[numero - 1]
            tipo: str = str(fila['tipo'])
            id_item: int = int(
                fila['id_alias'] if tipo == 'alias' else fila['id_producto']
            )
            await _mostrar_detalle_pendiente(
                query, context, tipo, id_item, pagina_actual,
            )
            return
        if dato.startswith('ok:'):
            partes = dato.split(':')
            if len(partes) == 3:
                _, tipo_lista, pagina_txt = partes
            else:
                _, pagina_txt = partes
                tipo_lista = 'alias'
            pagina = int(pagina_txt)
            filas, pagina_actual, _ = await _obtener_pendientes_pagina(
                pagina, tipo_lista,
            )
            for fila in filas:
                await _marcar_fila_verificada(fila)
            user_data.pop('pendientes_revision', None)
            await _mostrar_lista_pendientes(query, pagina_actual, tipo_lista)
            return

        estado: dict[str, Any] = user_data.get(
            'pendientes_revision', {},
        )
        if dato == 'd:list':
            if estado.get('origen') == 'menu_productos':
                busqueda = user_data.get('menu_productos')
                if (
                    not isinstance(busqueda, dict)
                    or _estado_caducado(busqueda)
                    or busqueda.get('etapa') != 'resultados'
                    or busqueda.get('chat_id') != query.message.chat_id
                    or busqueda.get('message_id') != query.message.message_id
                ):
                    user_data.pop('pendientes_revision', None)
                    await _editar_mensaje_seguro(
                        query,
                        'La búsqueda ya no está activa.',
                        InlineKeyboardMarkup([[
                            InlineKeyboardButton(
                                '‹ Verificación',
                                callback_data='m:verify',
                            ),
                        ]]),
                    )
                    return
                await mostrar_resultados_productos(
                    context, busqueda,
                )
                user_data.pop('pendientes_revision', None)
                return
            await _mostrar_lista_pendientes(
                query, int(estado['pagina']), str(estado['tipo']),
            )
            return
        if dato == 'd:back':
            estado['stage'] = 'detail'
            await _mostrar_detalle_pendiente(
                query, context, estado['tipo'], estado['id_item'],
                estado['pagina'],
            )
            return
        if dato == 'd:ok':
            await _marcar_fila_verificada({
                'tipo': estado['tipo'],
                'id_alias': estado['id_item'],
                'id_producto': estado['id_item'],
            })
            pagina = int(estado['pagina'])
            user_data.pop('pendientes_revision', None)
            if estado.get('origen') == 'menu_productos':
                busqueda = user_data.get('menu_productos')
                if (
                    isinstance(busqueda, dict)
                    and not _estado_caducado(busqueda)
                ):
                    await mostrar_resultados_productos(
                        context, busqueda,
                    )
                    return
            await _mostrar_lista_pendientes(query, pagina, str(estado['tipo']))
            return
        if dato == 'd:category':
            categorias = await asyncio.to_thread(listar_categorias)
            botones = [
                [InlineKeyboardButton(
                    str(categoria['nombre']),
                    callback_data='cat:' + str(categoria['id_categoria']),
                )]
                for categoria in categorias
            ]
            botones.extend([
                [InlineKeyboardButton('➕ Nueva categoría', callback_data='cat:new')],
                [InlineKeyboardButton('✏️ Renombrar categoría', callback_data='cat:rename')],
                [InlineKeyboardButton('🔀 Fusionar categoría…', callback_data='cat:merge')],
                [InlineKeyboardButton('‹ Volver', callback_data='d:back')],
            ])
            estado['stage'] = 'category_edit'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(
                query,
                'Selecciona la categoría:',
                InlineKeyboardMarkup(botones),
            )
            return
        if dato == 'd:merge':
            detalle = await asyncio.to_thread(obtener_detalle_pendiente, 'producto', int(estado['id_item']))
            if detalle is None:
                logger.warning(
                    '[BOT] No se encontró el producto seleccionado para fusionar',
                )
                return
            similares = await asyncio.to_thread(listar_productos_similares, str(detalle['nombre_estandar']), 8)
            botones = [[InlineKeyboardButton(str(p['nombre_estandar']), callback_data='mergeprod:' + str(p['id_producto']))]
                       for p in similares if int(p['id_producto']) != int(estado['id_item'])]
            botones.extend([[InlineKeyboardButton('Escribir otro', callback_data='mergeprod:other')],
                            [InlineKeyboardButton('‹ Volver', callback_data='d:back')]])
            estado['stage'] = 'merge_product_select'
            await _editar_mensaje_seguro(query, 'Selecciona el producto destino:', InlineKeyboardMarkup(botones))
            return
        if dato == 'cat:merge':
            categorias = await asyncio.to_thread(listar_categorias)
            botones = [[InlineKeyboardButton(str(c['nombre']), callback_data='catorigin:' + str(c['id_categoria']))]
                       for c in categorias]
            botones.append([InlineKeyboardButton('‹ Volver', callback_data='d:back')])
            estado['stage'] = 'merge_category_origin'
            await _editar_mensaje_seguro(query, 'Selecciona la categoría que quieres fusionar:', InlineKeyboardMarkup(botones))
            return
        if dato.startswith('catorigin:'):
            origen_id = int(dato.split(':')[1])
            categorias = await asyncio.to_thread(listar_categorias)
            botones = [[InlineKeyboardButton(str(c['nombre']), callback_data='catmerge:' + str(origen_id) + ':' + str(c['id_categoria']))]
                       for c in categorias if int(c['id_categoria']) != origen_id]
            botones.append([InlineKeyboardButton('‹ Volver', callback_data='cat:merge')])
            estado['merge_origen'] = origen_id
            estado['stage'] = 'merge_category_select'
            await _editar_mensaje_seguro(query, 'Selecciona la categoría destino:', InlineKeyboardMarkup(botones))
            return
        if dato == 'mergeprod:other':
            estado['stage'] = 'await_merge_product_name'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(query, 'Escribe el nombre del producto destino:', InlineKeyboardMarkup([[InlineKeyboardButton('‹ Volver', callback_data='d:back')]]))
            return
        if dato.startswith('mergeprod:') and dato not in ('mergeprod:yes',):
            destino = int(dato.split(':')[1])
            conteos = await asyncio.to_thread(_conteos_producto, int(estado['id_item']))
            estado.update({'merge_destino': destino, 'stage': 'merge_product_confirm'})
            origen = await asyncio.to_thread(obtener_detalle_pendiente, 'producto', int(estado['id_item']))
            destino_detalle = await asyncio.to_thread(obtener_detalle_pendiente, 'producto', destino)
            if origen is None or destino_detalle is None:
                raise LookupError(
                    'No se encontró uno de los productos seleccionados',
                )
            nombre_origen = origen['nombre_estandar']
            nombre_destino = destino_detalle['nombre_estandar']
            lineas = conteos['lineas']
            alias = conteos['alias']
            await _editar_mensaje_seguro(query,
                f'{nombre_origen} pasará a ser {nombre_destino} '
                f'(se moverán {lineas} líneas y {alias} alias)',
                InlineKeyboardMarkup([[InlineKeyboardButton('✅ Sí, fusionar', callback_data='mergeprod:yes')], [InlineKeyboardButton('‹ Cancelar', callback_data='d:back')]]))
            return
        if dato == 'mergeprod:yes' and estado.get('stage') == 'merge_product_confirm':
            await asyncio.to_thread(fusionar_productos, int(estado['id_item']), int(estado['merge_destino']))
            user_data.pop('pendientes_revision', None)
            await _mostrar_lista_pendientes(query, int(estado['pagina']), 'producto')
            return
        if dato.startswith('catmerge:') and dato != 'catmerge:yes':
            _, origen_id_txt, destino_txt = dato.split(':')
            origen_id, destino = int(origen_id_txt), int(destino_txt)
            categorias = await asyncio.to_thread(listar_categorias)
            origen = next(c for c in categorias if int(c['id_categoria']) == origen_id)
            destino_cat = next(c for c in categorias if int(c['id_categoria']) == destino)
            nombre_origen = origen['nombre']
            nombre_destino = destino_cat['nombre']
            estado.update({'merge_origen': origen_id, 'merge_destino': destino, 'stage': 'merge_category_confirm'})
            await _editar_mensaje_seguro(
                query,
                f'{nombre_origen} pasará a ser {nombre_destino}.',
                InlineKeyboardMarkup([[InlineKeyboardButton('✅ Sí, fusionar', callback_data='catmerge:yes')], [InlineKeyboardButton('‹ Cancelar', callback_data='d:back')]]))
            return
        if dato == 'catmerge:yes' and estado.get('stage') == 'merge_category_confirm':
            await asyncio.to_thread(fusionar_categorias, int(estado['merge_origen']), int(estado['merge_destino']))
            user_data.pop('pendientes_revision', None)
            await _mostrar_lista_pendientes(query, int(estado['pagina']), 'producto')
            return
        if dato == 'd:unit':
            estado['stage'] = 'unit_edit'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(
                query,
                'Selecciona la unidad:',
                InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton('kg', callback_data='unit:kg'),
                        InlineKeyboardButton('l', callback_data='unit:l'),
                        InlineKeyboardButton('ud', callback_data='unit:ud'),
                    ],
                    [InlineKeyboardButton('‹ Volver', callback_data='d:back')],
                ]),
            )
            return
        if dato == 'd:product':
            if estado.get('tipo') != 'alias':
                await _editar_mensaje_seguro(query, 'Esta opción no está disponible.')
                return
            estado['stage'] = 'product_edit'
            _renovar_estado(estado)
            botones = [
                [InlineKeyboardButton(
                    '🔎 Buscar producto existente',
                    callback_data='prod:search',
                )],
                [InlineKeyboardButton(
                    'Crear producto nuevo', callback_data='prod:other',
                )],
                [InlineKeyboardButton(
                    '‹ Volver', callback_data='d:back',
                )],
            ]
            await _editar_mensaje_seguro(
                query,
                '¿Quieres buscar un producto existente o crear uno nuevo?',
                InlineKeyboardMarkup(botones),
            )
            return
        if dato == 'd:rename_product':
            estado['stage'] = 'await_rename_product'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(
                query, 'Escribe el nuevo nombre del producto:',
                InlineKeyboardMarkup([[InlineKeyboardButton(
                    '‹ Volver', callback_data='d:back',
                )]]),
            )
            return
        if dato == 'cat:new':
            estado['category_creation_return_stage'] = estado.get('stage')
            estado['stage'] = 'await_new_category'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(
                query, 'Escribe el nombre de la nueva categoría:',
                InlineKeyboardMarkup([[InlineKeyboardButton(
                    '‹ Volver', callback_data='d:back',
                )]]),
            )
            return
        if dato == 'cat:rename':
            categorias = await asyncio.to_thread(listar_categorias)
            botones = [[InlineKeyboardButton(
                str(categoria['nombre']),
                callback_data='cat:rename:' + str(categoria['id_categoria']),
            )] for categoria in categorias]
            botones.append([InlineKeyboardButton(
                '‹ Volver', callback_data='d:back',
            )])
            estado['category_return_stage'] = estado.get('stage', 'category_edit')
            estado['stage'] = 'category_rename_select'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(
                query, 'Selecciona la categoría que quieres renombrar:',
                InlineKeyboardMarkup(botones),
            )
            return
        if dato.startswith('cat:'):
            partes_cat = dato.split(':')
            if len(partes_cat) == 3 and partes_cat[1] == 'rename':
                if estado.get('stage') != 'category_rename_select':
                    await _editar_mensaje_seguro(query, 'Vuelve a abrir la selección de categorías.')
                    return
                estado['id_categoria_renombrar'] = int(partes_cat[2])
                estado['stage'] = 'await_rename_category'
                _renovar_estado(estado)
                await _editar_mensaje_seguro(
                    query, 'Escribe el nuevo nombre de la categoría:',
                    InlineKeyboardMarkup([[InlineKeyboardButton(
                        '‹ Volver', callback_data='d:back',
                    )]]),
                )
                return
            if estado.get('stage') == 'category_rename_select':
                await _editar_mensaje_seguro(query, 'Elige una categoría de la lista.')
                return
            id_categoria: int = int(dato.split(':')[1])
            if estado.get('stage') == 'category_edit':
                actualizada = await asyncio.to_thread(
                    actualizar_categoria_producto,
                    int(estado['id_producto']),
                    id_categoria,
                )
                if not actualizada:
                    raise RuntimeError('No se pudo actualizar la categoría')
                estado['stage'] = 'detail'
                await _mostrar_detalle_pendiente(
                    query, context, estado['tipo'], estado['id_item'],
                    estado['pagina'],
                )
                return
            if estado.get('stage') == 'new_category':
                estado['id_categoria'] = id_categoria
                estado['stage'] = 'new_unit'
                _renovar_estado(estado)
                await _editar_mensaje_seguro(
                    query,
                    'Selecciona la unidad:',
                    InlineKeyboardMarkup([
                        [
                            InlineKeyboardButton(
                                'kg', callback_data='unit:kg',
                            ),
                            InlineKeyboardButton(
                                'l', callback_data='unit:l',
                            ),
                            InlineKeyboardButton(
                                'ud', callback_data='unit:ud',
                            ),
                        ],
                        [InlineKeyboardButton(
                            '‹ Volver', callback_data='d:back',
                        )],
                    ]),
                )
                return
        if dato.startswith('unit:'):
            unidad: str = dato.split(':')[1]
            if estado.get('stage') == 'unit_edit':
                actualizada = await asyncio.to_thread(
                    actualizar_unidad_producto,
                    int(estado['id_producto']),
                    unidad,
                )
                if not actualizada:
                    raise RuntimeError('No se pudo actualizar la unidad')
                estado['stage'] = 'detail'
                await _mostrar_detalle_pendiente(
                    query, context, estado['tipo'], estado['id_item'],
                    estado['pagina'],
                )
                return
            if estado.get('stage') == 'new_unit':
                if unidad not in ('kg', 'l', 'ud'):
                    await _editar_mensaje_seguro(
                        query, 'Selecciona una unidad válida.',
                    )
                    return
                id_categoria = estado.get('id_categoria')
                if id_categoria is None:
                    nombre_categoria = estado.get('nombre_categoria')
                    if not nombre_categoria:
                        raise RuntimeError(
                            'No hay una categoría para el nuevo producto',
                        )
                    id_categoria, _creada = await asyncio.to_thread(
                        crear_categoria, nombre_categoria,
                    )
                id_producto = await asyncio.to_thread(
                    crear_producto_revision,
                    estado['nombre_producto'],
                    int(id_categoria),
                    unidad,
                )
                await asyncio.to_thread(
                    _reasignar_alias_y_recalcular,
                    int(estado['id_item']), id_producto,
                )
                await _mostrar_detalle_pendiente(
                    query, context, 'alias', int(estado['id_item']),
                    int(estado['pagina']),
                )
                return
        if dato.startswith('prod:'):
            if dato == 'prod:search':
                if estado.get('stage') not in (
                    'product_edit', 'product_search_results',
                ):
                    await _editar_mensaje_seguro(
                        query, 'Esta búsqueda ya no está activa.',
                    )
                    return
                estado.pop('productos_busqueda', None)
                estado['stage'] = 'await_product_search'
                _renovar_estado(estado)
                await _editar_mensaje_seguro(
                    query,
                    'Escribe una palabra del nombre del producto existente:',
                    InlineKeyboardMarkup([[
                        InlineKeyboardButton(
                            '‹ Volver', callback_data='d:back',
                        ),
                    ]]),
                )
                return
            if dato.startswith('prod:select:'):
                partes_prod = dato.split(':')
                id_producto = int(partes_prod[2]) if len(partes_prod) == 3 else -1
                resultados = estado.get('productos_busqueda', [])
                if (
                    estado.get('stage') != 'product_search_results'
                    or id_producto not in {
                        int(fila['id_producto']) for fila in resultados
                    }
                ):
                    await _editar_mensaje_seguro(
                        query, 'Esta selección ya no está activa.',
                    )
                    return
                producto = await asyncio.to_thread(
                    obtener_detalle_pendiente, 'producto', id_producto,
                )
                if producto is None:
                    await _editar_mensaje_seguro(
                        query, 'El producto ya no está disponible.',
                    )
                    return
                await asyncio.to_thread(
                    _reasignar_alias_y_recalcular,
                    int(estado['id_item']), id_producto,
                )
                await _mostrar_detalle_pendiente(
                    query, context, 'alias', int(estado['id_item']),
                    int(estado['pagina']),
                )
                return
            if estado.get('stage') == 'product_existing_confirm':
                partes_prod = dato.split(':')
                if (
                    len(partes_prod) != 3
                    or partes_prod[1] != 'existing'
                    or int(partes_prod[2])
                    != int(estado.get('id_producto_existente', -1))
                ):
                    await _editar_mensaje_seguro(
                        query, 'Esta selección ya no está activa.',
                    )
                    return
                await asyncio.to_thread(
                    _reasignar_alias_y_recalcular,
                    int(estado['id_item']),
                    int(estado['id_producto_existente']),
                )
                await _mostrar_detalle_pendiente(
                    query, context, 'alias', int(estado['id_item']),
                    int(estado['pagina']),
                )
                return
            if dato != 'prod:other' or estado.get('stage') != 'product_edit':
                await _editar_mensaje_seguro(
                    query, 'Esta selección ya no está activa.',
                )
                return
            estado['stage'] = 'await_product_name'
            _renovar_estado(estado)
            await _editar_mensaje_seguro(
                query,
                'Escribe el nombre del producto nuevo:',
                InlineKeyboardMarkup([[InlineKeyboardButton(
                    '‹ Volver', callback_data='d:back',
                )]]),
            )
            return
        await _editar_mensaje_seguro(
            query, 'Esta opción ya no está disponible. Vuelve a la tarjeta.',
        )
    except Exception:
        logger.exception('[BOT] Error al gestionar pendientes inline')
        try:
            await _editar_mensaje_seguro(
                query,
                'No se pudo completar la acción. Inténtalo de nuevo más tarde.',
            )
        except Exception:
            logger.exception(
                '[BOT] No se pudo mostrar el error de la acción inline',
            )
