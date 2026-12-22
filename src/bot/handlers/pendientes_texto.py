"""Entrada de texto de los flujos de revisión."""

## -- ## -- ## -- ## --| IMPORT |-- ## -- ## -- ## -- ##
#--| Librerias Python
import asyncio
import logging
import math
from typing import Optional, Any
#--| Terceros
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes
#--| Mis imports
from config.settings import settings
from src.database.catalogo import obtener_formato_alias
from src.servicios.normalizacion import normalizar_texto
from src.servicios.pendientes import buscar_producto_revision
from src.servicios.revision import (
    listar_categorias,
    listar_productos_similares,
    renombrar_categoria,
    renombrar_producto,
    crear_categoria,
    obtener_detalle_pendiente,
    actualizar_categoria_producto,
)
from src.servicios.compra_manual import actualizar_campo, resolver_borrador
from src.bot.handlers.tickets import (
    _conteos_producto,
    manejar_texto_revision_ticket,
)
from src.bot.handlers.pendientes_listas import (
    _editar_mensaje_revision,
    _formatear_cantidad,
    _producto_verificado,
    _teclado_detalle,
    _texto_detalle_pendiente,
)
from src.bot.handlers.common import (
    _editar_mensaje_seguro,
    _estado_caducado,
    _obtener_user_data,
    _renovar_estado,
)
from src.bot.handlers.compra import (
    _mostrar_borrador_compra,
    _texto_contexto_medida,
    _unidades_compatibles,
)
from src.utils.logger import logger_personalizado


#----| Logger personalizado
logger: logging.Logger = logger_personalizado(
    'bot-pendientes-texto',
    'pendientes_texto.log',
)



## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Procesar texto de los flujos interactivos
async def manejar_texto_producto(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Procesa el texto que solicita cualquiera de los flujos interactivos."""
    if (update.effective_user is None
            or update.effective_user.id != settings.TELEGRAM_USER_ID):
        return
    if update.message is None:
        return
    user_data = _obtener_user_data(context)
    if await manejar_texto_revision_ticket(update, context):
        return

    #Así se priorizan flujos de compra y medida antes del texto de revisión.
    compra: dict[str, Any] = user_data.get('compra_manual', {})
    if compra:
        if _estado_caducado(compra):
            user_data.pop('compra_manual', None)
            await update.message.reply_text(
                'Estado caducado. Abre «Registrar compra» desde el menú.'
            )
            return
        if compra.get('stage') == 'await_field':
            try:
                borrador = actualizar_campo(
                    compra['borrador'],
                    str(compra['campo']),
                    update.message.text or '',
                )
                resuelto = await asyncio.to_thread(
                    resolver_borrador, borrador,
                )
                compra['borrador'] = resuelto or borrador
                compra.pop('campo', None)
                compra['stage'] = 'preview'
                await _mostrar_borrador_compra(context, compra)
            except Exception:
                logger.exception('[BOT] No se pudo actualizar el borrador')
                await update.message.reply_text(
                    'No se pudo actualizar ese campo. Vuelve a intentarlo.'
                )
            return

    medida: dict[str, Any] = user_data.get('medida_actual', {})
    if medida:
        if _estado_caducado(medida):
            user_data.pop('medida_actual', None)
            await update.message.reply_text(
                'La entrada de medida caducó. Puedes retomarla en '
                'Menú → Verificación → Sin medida, sin reenviar el ticket.'
            )
            return
        if medida.get('stage') == 'await_quantity':
            try:
                cantidad = float(
                    (update.message.text or '').strip().replace(',', '.'),
                )
                if not math.isfinite(cantidad) or cantidad <= 0:
                    raise ValueError('La cantidad debe ser positiva')
            except ValueError:
                await update.message.reply_text(
                    'Escribe una cantidad válida mayor que cero.'
                )
                return
            medida['cantidad'] = cantidad
            medida['stage'] = 'await_unit'
            _renovar_estado(medida)
            id_linea = int(medida['id_linea'])
            unidades = medida.get('unidades_compatibles') or (
                _unidades_compatibles(medida.get('unidad_base'))
            )
            if not unidades:
                medida.pop('cantidad', None)
                medida['stage'] = 'await_quantity'
                await update.message.reply_text(
                    'No se conoce la unidad base del producto. '
                    'Vincula la línea con un producto antes de medirla.'
                )
                return
            if medida.get('origen') == 'sin_medida':
                unit_buttons = [InlineKeyboardButton(
                    unidad, callback_data=f'sm:unit:{id_linea}:{unidad}',
                ) for unidad in unidades]
                cancel_button = InlineKeyboardButton(
                    '‹ Cancelar', callback_data=f'sm:cancel:{id_linea}',
                )
            else:
                id_transaccion = int(medida['id_transaccion'])
                unit_buttons = [InlineKeyboardButton(
                    unidad,
                    callback_data=f'med:unit:{id_transaccion}:{id_linea}:{unidad}',
                ) for unidad in unidades]
                cancel_button = InlineKeyboardButton(
                    '‹ Cancelar',
                    callback_data=f'med:cancel:{id_transaccion}:{id_linea}',
                )
            await _editar_mensaje_seguro(
                context.bot,
                f'{_texto_contexto_medida(medida)}\n'
                f'Cantidad: {_formatear_cantidad(cantidad)}\n'
                'Selecciona la unidad compatible para calcular el precio '
                'por unidad base (€/kg, €/l o €/ud):',
                InlineKeyboardMarkup([
                    unit_buttons,
                    [cancel_button],
                ]),
                chat_id=medida['chat_id'],
                message_id=medida['message_id'],
            )
            return

    estado: dict[str, Any] = user_data.get(
        'pendientes_revision', {},
    )
    if estado and _estado_caducado(estado):
        user_data.pop('pendientes_revision', None)
        await update.message.reply_text(
            'La ficha caducó. Abre de nuevo Menú → Verificación.'
        )
        return
    if (
        estado.get('chat_id') is not None
        and getattr(update.message, 'chat_id', None) is not None
        and estado['chat_id'] != update.message.chat_id
    ):
        return
    if estado.get('stage') == 'await_format_quantity':
        try:
            cantidad_formato = float(
                (update.message.text or '').strip().replace(',', '.'),
            )
            if not math.isfinite(cantidad_formato) or cantidad_formato <= 0:
                raise ValueError('La cantidad debe ser positiva')
        except ValueError:
            await update.message.reply_text(
                'Escribe una cantidad válida mayor que cero.'
            )
            return
        id_alias = int(estado['id_item'])
        estado['formato_cantidad'] = cantidad_formato
        estado['stage'] = 'format_unit'
        _renovar_estado(estado)
        botones_unidad = [
            InlineKeyboardButton(
                unidad, callback_data=f'fmt:unit:{id_alias}:{unidad}',
            )
            for unidad in ('kg', 'l', 'ud')
        ]
        await _editar_mensaje_revision(
            context,
            estado,
            'Selecciona la unidad del formato fijo:',
            InlineKeyboardMarkup([botones_unidad]),
        )
        return
    stage = estado.get('stage')
    texto_nombre = (update.message.text or '').strip()
    teclado_volver = InlineKeyboardMarkup([[InlineKeyboardButton(
        '‹ Volver', callback_data='d:back',
    )]])
    if stage == 'await_merge_product_name':
        destino = await asyncio.to_thread(buscar_producto_revision, normalizar_texto(texto_nombre))
        if destino is None or int(destino) == int(estado['id_item']):
            await _editar_mensaje_revision(context, estado, 'No encontré otro producto con ese nombre. Escribe otro nombre:', teclado_volver)
            return
        conteos = await asyncio.to_thread(_conteos_producto, int(estado['id_item']))
        origen = await asyncio.to_thread(obtener_detalle_pendiente, 'producto', int(estado['id_item']))
        destino_detalle = await asyncio.to_thread(obtener_detalle_pendiente, 'producto', int(destino))
        if origen is None or destino_detalle is None:
            raise LookupError(
                'No se encontró uno de los productos seleccionados',
            )
        estado.update({'merge_destino': int(destino), 'stage': 'merge_product_confirm'})
        nombre_origen = origen['nombre_estandar']
        nombre_destino = destino_detalle['nombre_estandar']
        lineas = conteos['lineas']
        alias = conteos['alias']
        await _editar_mensaje_revision(context, estado,
            f'{nombre_origen} pasará a ser {nombre_destino} '
            f'(se moverán {lineas} líneas y {alias} alias)',
            InlineKeyboardMarkup([[InlineKeyboardButton('✅ Sí, fusionar', callback_data='mergeprod:yes')], [InlineKeyboardButton('‹ Cancelar', callback_data='d:back')]]))
        return
    if stage == 'await_rename_product':
        nombre = normalizar_texto(texto_nombre)
        if not nombre:
            await _editar_mensaje_revision(
                context, estado, 'Escribe un nombre de producto válido:',
                teclado_volver,
            )
            return
        try:
            resultado = await asyncio.to_thread(
                renombrar_producto, int(estado['id_producto']), nombre,
            )
            if resultado == 'duplicado':
                await _mostrar_detalle_por_mensaje(
                    context, estado,
                    'Ya existe un producto con ese nombre.',
                )
            elif resultado == 'no_existe':
                await _editar_mensaje_revision(
                    context, estado,
                    'El producto ya no existe. Abre Menú → Verificación.',
                    teclado_volver,
                )
            else:
                await _mostrar_detalle_por_mensaje(context, estado)
        except Exception:
            logger.exception('[BOT] Error al renombrar producto')
            await _editar_mensaje_revision(
                context, estado,
                'No se pudo renombrar el producto. Escribe otro nombre:',
                teclado_volver,
            )
        return
    if stage == 'await_new_category':
        if not texto_nombre:
            await _editar_mensaje_revision(
                context, estado, 'Escribe un nombre de categoría válido:',
                teclado_volver,
            )
            return
        try:
            retorno = estado.pop('category_creation_return_stage', None)
            if retorno == 'new_category':
                estado['nombre_categoria'] = texto_nombre
                estado['stage'] = 'new_unit'
                _renovar_estado(estado)
                await _editar_mensaje_revision(
                    context, estado,
                    'Selecciona la unidad. La categoría se creará al confirmar:',
                    InlineKeyboardMarkup([
                        [InlineKeyboardButton(
                            unidad, callback_data=f'unit:{unidad}',
                        ) for unidad in ('kg', 'l', 'ud')],
                        [InlineKeyboardButton('‹ Volver', callback_data='d:back')],
                    ]),
                )
                return
            id_categoria, _creada = await asyncio.to_thread(
                crear_categoria, texto_nombre,
            )
            actualizada = await asyncio.to_thread(
                actualizar_categoria_producto,
                int(estado['id_producto']), id_categoria,
            )
            if not actualizada:
                raise RuntimeError('No se pudo asignar la categoría')
            await _mostrar_detalle_por_mensaje(context, estado)
        except Exception:
            logger.exception('[BOT] Error al crear categoría')
            await _editar_mensaje_revision(
                context, estado,
                'No se pudo crear la categoría. Escribe otro nombre:',
                teclado_volver,
            )
        return
    if stage == 'await_rename_category':
        if not texto_nombre:
            await _editar_mensaje_revision(
                context, estado, 'Escribe un nombre de categoría válido:',
                teclado_volver,
            )
            return
        try:
            resultado = await asyncio.to_thread(
                renombrar_categoria,
                int(estado['id_categoria_renombrar']), texto_nombre,
            )
            if resultado == 'duplicada':
                _renovar_estado(estado)
                await _editar_mensaje_revision(
                    context, estado,
                    'Ya existe una categoría con ese nombre. Escribe otro nombre:',
                    teclado_volver,
                )
                return
            if resultado == 'no_existe':
                await _editar_mensaje_revision(
                    context, estado,
                    'La categoría ya no existe. Abre Menú → Verificación.',
                    teclado_volver,
                )
                return
            retorno = estado.pop('category_return_stage', 'category_edit')
            id_renombrada = int(estado.pop('id_categoria_renombrar'))
            if retorno == 'new_category':
                estado['id_categoria'] = id_renombrada
                estado['stage'] = 'new_unit'
                _renovar_estado(estado)
                await _editar_mensaje_revision(
                    context, estado, 'Categoría renombrada. Selecciona la unidad:',
                    InlineKeyboardMarkup([
                        [InlineKeyboardButton(
                            unidad, callback_data=f'unit:{unidad}',
                        ) for unidad in ('kg', 'l', 'ud')],
                        [InlineKeyboardButton('‹ Volver', callback_data='d:back')],
                    ]),
                )
            else:
                await _mostrar_detalle_por_mensaje(
                    context, estado, 'Categoría renombrada.',
                )
        except Exception:
            logger.exception('[BOT] Error al renombrar categoría')
            await _editar_mensaje_revision(
                context, estado,
                'No se pudo renombrar la categoría. Escribe otro nombre:',
                teclado_volver,
            )
        return
    if stage == 'await_product_search':
        texto_busqueda = (update.message.text or '').strip()
        if not texto_busqueda:
            await _editar_mensaje_revision(
                context, estado,
                'Escribe una palabra del nombre del producto existente:',
                teclado_volver,
            )
            return
        try:
            productos = await asyncio.to_thread(
                listar_productos_similares, texto_busqueda, 5,
            )
            estado['productos_busqueda'] = productos
            estado['stage'] = 'product_search_results'
            _renovar_estado(estado)
            botones = [
                [InlineKeyboardButton(
                    f'{producto["nombre_estandar"]} · '
                    f'{producto["unidad_base"]}',
                    callback_data=(
                        f'prod:select:{producto["id_producto"]}'
                    ),
                )]
                for producto in productos
            ]
            botones.extend([
                [InlineKeyboardButton(
                    '🔎 Buscar otra palabra', callback_data='prod:search',
                )],
                [InlineKeyboardButton('‹ Volver', callback_data='d:back')],
            ])
            await _editar_mensaje_revision(
                context,
                estado,
                (
                    'Selecciona el producto existente:'
                    if productos
                    else 'No encontré productos. Prueba otra palabra:'
                ),
                InlineKeyboardMarkup(botones),
            )
        except Exception:
            logger.exception('[BOT] Error al buscar productos existentes')
            await _editar_mensaje_revision(
                context, estado,
                'No se pudo buscar el producto. Escribe otra palabra:',
                teclado_volver,
            )
        return
    if stage != 'await_product_name':
        return
    nombre_producto: str = normalizar_texto(update.message.text or '')
    if not nombre_producto:
        await _editar_mensaje_revision(
            context, estado, 'Escribe un nombre de producto válido:',
            teclado_volver,
        )
        return
    try:
        id_producto = await asyncio.to_thread(
            buscar_producto_revision, nombre_producto,
        )
        if id_producto is not None:
            detalle_existente = await asyncio.to_thread(
                obtener_detalle_pendiente, 'producto', int(id_producto),
            )
            if detalle_existente is None:
                raise LookupError('No se encontró el producto existente')
            estado['id_producto_existente'] = int(id_producto)
            estado['stage'] = 'product_existing_confirm'
            _renovar_estado(estado)
            await _editar_mensaje_revision(
                context,
                estado,
                f'Ya existe «{detalle_existente["nombre_estandar"]}». '
                '¿Quieres usarlo sin crear un duplicado?',
                InlineKeyboardMarkup([
                    [InlineKeyboardButton(
                        'Usar producto existente',
                        callback_data=f'prod:existing:{id_producto}',
                    )],
                    [InlineKeyboardButton('‹ Volver', callback_data='d:back')],
                ]),
            )
            return
        categorias = await asyncio.to_thread(listar_categorias)
        if not categorias:
            raise RuntimeError('No hay categorías disponibles')
        estado['nombre_producto'] = nombre_producto
        estado['stage'] = 'new_category'
        _renovar_estado(estado)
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
            [InlineKeyboardButton('‹ Volver', callback_data='d:back')],
        ])
        await _editar_mensaje_revision(
            context,
            estado,
            'Selecciona la categoría del nuevo producto:',
            InlineKeyboardMarkup(botones),
        )
    except Exception:
        logger.exception('[BOT] Error al procesar el nuevo producto')
        await _editar_mensaje_revision(
            context, estado,
            'No se pudo procesar el producto. Escribe otro nombre:',
        )


#----| Mostrar detalle después de procesar un nombre
async def _mostrar_detalle_por_mensaje(
        context: ContextTypes.DEFAULT_TYPE,
        estado: dict[str, Any], aviso: Optional[str] = None) -> None:
    """Actualiza el mensaje del flujo tras procesar un nombre escrito."""
    tipo = str(estado.get('tipo', 'alias'))
    detalle = await asyncio.to_thread(
        obtener_detalle_pendiente, tipo, int(estado['id_item']),
    )
    if detalle is None:
        raise LookupError('No se encontró el alias seleccionado')
    formato = (
        await asyncio.to_thread(obtener_formato_alias, int(estado['id_item']))
        if tipo == 'alias' else None
    )
    verificado = (
        await asyncio.to_thread(
            _producto_verificado, int(detalle['id_producto']),
        )
        if tipo == 'producto' else False
    )
    estado['tipo'] = tipo
    estado['id_producto'] = int(detalle['id_producto'])
    estado['stage'] = 'detail'
    _renovar_estado(estado)
    texto = _texto_detalle_pendiente(detalle, formato)
    if aviso:
        texto = f'{texto}\n\n{aviso}'
    await _editar_mensaje_revision(
        context,
        estado,
        texto,
        _teclado_detalle(tipo, int(estado['id_item']), verificado),
    )
