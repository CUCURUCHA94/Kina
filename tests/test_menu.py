import asyncio
import time
from datetime import datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from src.bot import menu
from config.settings import settings
from src.bot.handlers import pendientes_callbacks, pendientes_listas
from src.bot.menu_handlers import acciones, texto
from src.main import post_init


def ejecutar(coro: Any) -> Any:
    return asyncio.run(coro)


def fake(**atributos: Any) -> Any:
    return SimpleNamespace(**atributos)


def update_callback(
        dato: str, user_id: int | None = None) -> tuple[Any, Any]:
    query = fake(
        data=dato,
        message=fake(
            chat_id=10,
            message_id=20,
            reply_photo=AsyncMock(),
            reply_text=AsyncMock(),
        ),
        answer=AsyncMock(),
        edit_message_text=AsyncMock(),
    )
    user = settings.TELEGRAM_USER_ID if user_id is None else user_id
    return fake(
        callback_query=query,
        effective_user=fake(id=user),
    ), query


def test_menu_principal_solo_se_muestra_al_usuario_autorizado():
    mensaje = fake(reply_text=AsyncMock())
    update = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=mensaje,
    )
    ejecutar(menu.cmd_menu(update, fake()))
    texto = mensaje.reply_text.await_args.args[0]
    kwargs = mensaje.reply_text.await_args.kwargs
    assert texto == 'Menú principal:'
    botones = kwargs['reply_markup'].inline_keyboard
    assert [fila[0].callback_data for fila in botones] == [
        'm:stats', 'm:verify', 'm:classify', 'm:tickets', 'm:compra', 'm:help',
    ]
    assert [fila[0].text for fila in botones][-2:] == [
        '🛒 Registrar compra', '❓ Ayuda',
    ]


def test_ayuda_de_telegram_solo_muestra_comandos_no_cubiertos_por_menu():
    bot = fake(set_my_commands=AsyncMock())
    ejecutar(post_init(fake(bot=bot)))

    comandos = [
        comando.command
        for comando in bot.set_my_commands.await_args.args[0]
    ]
    assert comandos == ['start', 'ayuda', 'menu', 'cancelar']


def test_submenu_verificacion_muestra_opciones_en_orden():
    update, query = update_callback('m:verify')
    query.message.text = 'Menú principal:'
    ejecutar(menu.manejar_callback_menu(update, fake(user_data={})))

    botones = query.message.reply_text.await_args.kwargs[
        'reply_markup'
    ].inline_keyboard
    assert [fila[0].text for fila in botones] == [
        '🏷️ Alias',
        '✏️ Editar productos',
        '📏 Sin medida',
        '📦 Pendientes de productos',
        '‹ Menú principal',
    ]
    assert [fila[0].callback_data for fila in botones] == [
        'm:verify:alias',
        'm:products',
        'm:sin_medida',
        'm:verify:producto',
        'm:home',
    ]


def test_volver_a_verificacion_invalida_fichas_de_otros_flujos():
    update, query = update_callback('m:verify')
    contexto = fake(user_data={
        'pendientes_revision': {'id': 12},
        'medida_actual': {'id_linea': 23},
        'ticket_revision': {'id_transaccion': 34},
    })

    ejecutar(menu.manejar_callback_menu(update, contexto))

    assert 'pendientes_revision' not in contexto.user_data
    assert 'medida_actual' not in contexto.user_data
    assert 'ticket_revision' not in contexto.user_data
    query.edit_message_text.assert_awaited_once()


def test_selector_pendientes_usa_los_emojis_de_verificacion():
    update = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=fake(reply_text=AsyncMock()),
    )
    with patch.object(pendientes_listas, '_limpiar_espera_nombre'):
        ejecutar(pendientes_listas.cmd_pendientes(update, fake()))

    teclado = update.message.reply_text.await_args.kwargs['reply_markup']
    assert [[boton.text for boton in fila] for fila in teclado.inline_keyboard] == [
        ['🏷️ Alias', '📦 Productos'],
        ['📏 Sin medida'],
    ]
    assert [[boton.callback_data for boton in fila]
            for fila in teclado.inline_keyboard] == [
        ['pend:alias:0', 'pend:producto:0'],
        ['sm:list:0'],
    ]


def test_ficha_verificacion_deja_navegacion_al_final():
    teclado = pendientes_listas._teclado_detalle('alias', 8, False)

    assert [[boton.text for boton in fila]
            for fila in teclado.inline_keyboard][-1] == [
        '‹ Lista', '‹ Verificación',
    ]
    assert [[boton.callback_data for boton in fila]
            for fila in teclado.inline_keyboard][-1] == [
        'd:list', 'm:verify',
    ]


def test_ficha_sin_medida_deja_navegacion_al_final():
    query = fake()
    fila = {'id_linea': 8, 'id_alias': None}
    with (
        patch.object(
            pendientes_listas, 'obtener_linea_sin_medida', return_value=fila,
        ),
        patch.object(
            pendientes_listas, 'texto_tarjeta_sin_medida',
            return_value='Detalle',
        ),
        patch.object(
            pendientes_listas, '_editar_mensaje_seguro', AsyncMock(),
        ) as editar,
    ):
        ejecutar(pendientes_listas._mostrar_tarjeta_sin_medida(query, 8, 2))

    teclado = editar.await_args.args[2]
    assert [[boton.text for boton in fila]
            for fila in teclado.inline_keyboard][-1] == [
        '‹ Lista', '‹ Verificación',
    ]
    assert [[boton.callback_data for boton in fila]
            for fila in teclado.inline_keyboard][-1] == [
        'sm:list:2', 'm:verify',
    ]


def test_submenu_estadisticas_incluye_opciones_y_boton_menu():
    update, query = update_callback('m:stats')
    query.message.text = 'Menú principal:'
    ejecutar(menu.manejar_callback_menu(update, fake(user_data={})))
    texto = query.message.reply_text.await_args.args[0]
    kwargs = query.message.reply_text.await_args.kwargs
    assert texto == 'Estadísticas:'
    botones = kwargs['reply_markup'].inline_keyboard
    assert [fila[0].callback_data for fila in botones] == [
        'm:expense', 'm:category', 'm:store', 'm:price_query',
        'm:price', 'm:home',
    ]
    assert botones[0][0].text == '📅 Gasto mensual'
    assert botones[1][0].text == '🏷️ Por categoría'
    assert botones[2][0].text == '🏪 Por establecimiento'
    assert botones[3][0].text == '💶 Consultar precio'
    assert botones[4][0].text == '💸 Más barato'


def test_submenu_tickets_muestra_historial_y_revision():
    update, query = update_callback('m:tickets')
    query.message.text = 'Menú principal:'
    ejecutar(menu.manejar_callback_menu(update, fake(user_data={})))

    botones = query.message.reply_text.await_args.kwargs[
        'reply_markup'
    ].inline_keyboard
    assert [fila[0].text for fila in botones] == [
        '📋 Revisar tickets',
        '🗂️ Ver tickets subidos',
        '🔄 Reintentar pendientes',
        '‹ Menú',
    ]


def test_historial_tickets_abre_la_lista_paginas():
    update, query = update_callback('m:tickets_hist')
    contexto = fake(user_data={})
    with patch.object(
        acciones, 'mostrar_tickets_subidos', AsyncMock(),
    ) as mostrar:
        ejecutar(menu.manejar_callback_menu(update, contexto))

    mostrar.assert_awaited_once_with(
        query,
        user_data=contexto.user_data,
    )


def test_registrar_compra_crea_una_pantalla_nueva_bajo_el_menu():
    update, query = update_callback('m:compra')
    pantalla = fake(chat_id=10, message_id=30)
    query.message.reply_text = AsyncMock(return_value=pantalla)
    contexto = fake(user_data={})

    ejecutar(menu.manejar_callback_menu(update, contexto))

    query.message.reply_text.assert_awaited_once()
    assert contexto.user_data['menu_compra']['chat_id'] == 10
    assert contexto.user_data['menu_compra']['message_id'] == 30
    query.edit_message_text.assert_not_awaited()


def test_verificacion_abre_la_lista_con_tipo_seleccionado():
    update, query = update_callback('m:verify:alias')
    with patch.object(acciones, 'abrir_pendientes', AsyncMock()) as abrir:
        ejecutar(menu.manejar_callback_menu(update, fake(user_data={})))
    abrir.assert_awaited_once_with(query, 'alias', 0)


def test_estadisticas_muestra_periodos_y_volver_al_submenu():
    update, query = update_callback('m:category')
    ejecutar(menu.manejar_callback_menu(update, fake(user_data={})))
    botones = query.edit_message_text.await_args.kwargs['reply_markup'].inline_keyboard
    assert [fila[0].callback_data for fila in botones] == [
        'm:per:cat:0', 'm:per:cat:3', 'm:per:cat:6', 'm:per:cat:12',
        'm:periodo:custom:cat', 'm:stats',
    ]


def test_periodo_personalizado_se_abre_desde_el_selector():
    update, query = update_callback('m:periodo:custom:gasto')
    contexto = fake(user_data={})

    ejecutar(menu.manejar_callback_menu(update, contexto))

    assert contexto.user_data['menu_periodo']['informe'] == 'gasto'
    assert 'número de meses' in query.edit_message_text.await_args.args[0]
    teclado = query.edit_message_text.await_args.kwargs['reply_markup']
    assert teclado.inline_keyboard[0][0].callback_data == (
        'm:periodo:back:gasto'
    )


def test_periodo_personalizado_acepta_meses_y_vuelve_a_resultados():
    estado = {
        'informe': 'cat',
        'chat_id': 10,
        'message_id': 20,
        'expira_en': time.time() + 300,
    }
    contexto = fake(
        user_data={'menu_periodo': estado},
        bot=fake(edit_message_text=AsyncMock()),
    )
    update = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=fake(text='9', chat_id=10, reply_text=AsyncMock()),
    )
    with patch.object(
        texto, '_ejecutar_periodo_personalizado', AsyncMock(),
    ) as ejecutar_informe:
        ejecutar(texto.manejar_texto_menu(update, contexto))

    ejecutar_informe.assert_awaited_once_with(contexto, estado, 9)
    assert 'menu_periodo' not in contexto.user_data


def test_consulta_de_precio_del_menu_muestra_el_resultado_y_regresa():
    update, query = update_callback('m:price_query')
    contexto = fake(
        user_data={},
        bot=fake(edit_message_text=AsyncMock()),
    )
    ejecutar(menu.manejar_callback_menu(update, contexto))
    assert 'menu_precio' in contexto.user_data

    mensaje = fake(
        text='leche en Tienda',
        chat_id=10,
        reply_text=AsyncMock(),
    )
    update_texto = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=mensaje,
    )
    with patch.object(
        texto, '_consultar_precio',
        AsyncMock(return_value='Precio de ejemplo'),
    ) as consultar:
        ejecutar(texto.manejar_texto_menu(update_texto, contexto))

    consultar.assert_awaited_once_with('leche en Tienda')
    argumentos = contexto.bot.edit_message_text.await_args.kwargs
    assert argumentos['text'] == 'Precio de ejemplo'
    assert argumentos['reply_markup'].inline_keyboard[0][0].callback_data == (
        'm:stats'
    )
    assert 'menu_precio' not in contexto.user_data


def test_busqueda_de_producto_del_menu_vuelve_a_la_lista_seleccionada():
    contexto = fake(
        user_data={
            'menu_productos': {
                'etapa': 'esperando',
                'chat_id': 10,
                'message_id': 20,
                'expira_en': time.time() + 300,
            },
        },
        bot=fake(edit_message_text=AsyncMock()),
    )
    update_texto = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=fake(text='leche', chat_id=10, reply_text=AsyncMock()),
    )
    productos = [{
        'id_producto': 8,
        'nombre_estandar': 'Leche entera',
        'unidad_base': 'l',
    }]
    with patch.object(
        texto, 'listar_productos_similares', return_value=productos,
    ):
        ejecutar(texto.manejar_texto_menu(update_texto, contexto))

    estado = contexto.user_data['menu_productos']
    teclado = contexto.bot.edit_message_text.await_args.kwargs['reply_markup']
    assert teclado.inline_keyboard[0][0].callback_data == (
        f'm:product:{estado["token"]}:8'
    )

    update, query = update_callback(
        f'm:product:{estado["token"]}:8',
    )
    with patch.object(
        texto, '_mostrar_detalle_pendiente', AsyncMock(),
    ) as abrir:
        ejecutar(menu.manejar_callback_menu(update, contexto))

    abrir.assert_awaited_once_with(query, contexto, 'producto', 8, 0)
    assert contexto.user_data['pendientes_revision']['origen'] == (
        'menu_productos'
    )


def test_volver_de_ficha_retorna_a_la_busqueda_de_productos():
    estado_busqueda = {
        'etapa': 'resultados',
        'consulta': 'leche',
        'chat_id': 10,
        'message_id': 20,
        'expira_en': time.time() + 300,
        'productos': [{
            'id_producto': 8,
            'nombre_estandar': 'Leche entera',
            'unidad_base': 'l',
        }],
    }
    contexto = fake(
        user_data={
            'menu_productos': estado_busqueda,
            'pendientes_revision': {
                'stage': 'detail',
                'origen': 'menu_productos',
                'tipo': 'producto',
                'id_item': 8,
                'pagina': 0,
                'chat_id': 10,
                'message_id': 20,
                'expira_en': time.time() + 300,
            },
        },
        bot=fake(edit_message_text=AsyncMock()),
    )
    update, query = update_callback('d:list')
    with patch.object(
        texto, 'listar_productos_similares', return_value=[{
            'id_producto': 8,
            'nombre_estandar': 'Leche entera actualizada',
            'unidad_base': 'l',
        }],
    ) as buscar:
        ejecutar(pendientes_callbacks.manejar_callback_pendientes(
            update, contexto,
        ))

    buscar.assert_called_once_with('leche', 5)
    assert 'pendientes_revision' not in contexto.user_data
    teclado = contexto.bot.edit_message_text.await_args.kwargs['reply_markup']
    assert teclado.inline_keyboard[0][0].text == (
        'Leche entera actualizada · l'
    )
    assert query.answer.await_count == 1


def test_clasificar_reutiliza_el_resumen_del_comando():
    update, query = update_callback('m:classify')
    with patch.object(acciones, '_clasificar_y_resumir',
               AsyncMock(return_value='Resumen mock')) as clasificar:
        ejecutar(menu.manejar_callback_menu(update, fake(user_data={})))
    clasificar.assert_awaited_once_with()
    assert query.edit_message_text.await_args.args[0] == 'Resumen mock'
    assert query.edit_message_text.await_args.kwargs['reply_markup'].inline_keyboard[0][0].callback_data == 'm:home'


def test_menu_revisar_abre_lista_interactiva_de_tickets():
    update, query = update_callback('m:review')
    context = fake(user_data={})
    with patch.object(
        acciones, 'mostrar_tickets_revisar', AsyncMock(),
    ) as mostrar:
        ejecutar(menu.manejar_callback_menu(update, context))

    mostrar.assert_awaited_once_with(query, user_data=context.user_data)
    query.edit_message_text.assert_not_awaited()


def test_reintento_del_menu_no_muestra_exito_si_falla():
    update, query = update_callback('m:retry')
    with patch.object(
        acciones, 'reintentar_pendientes_job', AsyncMock(return_value=False),
    ):
        ejecutar(menu.manejar_callback_menu(update, fake(user_data={})))

    assert 'No se pudo completar' in query.edit_message_text.await_args.args[0]


def test_mas_barato_del_menu_muestra_coincidencias_seleccionables():
    update_callback_menu, query = update_callback('m:price')
    context = fake(user_data={}, bot=fake(edit_message_text=AsyncMock()))
    ejecutar(menu.manejar_callback_menu(update_callback_menu, context))

    update = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=fake(text='Leche', chat_id=10),
    )
    productos = [{
        'id_producto': 45,
        'nombre_estandar': 'Leche entera',
        'unidad_base': 'l',
    }]
    with patch.object(
            texto, 'listar_productos_similares',
            return_value=productos) as buscar:
        ejecutar(menu.manejar_texto_menu(update, context))
    buscar.assert_called_once_with('Leche', 5)
    assert query.edit_message_text.await_args.args[0].startswith('Escribe')
    args = context.bot.edit_message_text.await_args.kwargs
    assert args['text'] == 'Selecciona el producto:'
    assert len(args['reply_markup'].inline_keyboard) == 2
    assert args['reply_markup'].inline_keyboard[0][0].text == 'Leche entera · l'
    assert args['reply_markup'].inline_keyboard[-1][0].text == '⬅️ Volver'
    assert context.user_data['menu_busqueda_producto']['etapa'] == 'resultados'


def test_buscar_producto_con_argumento_busca_directamente():
    mensaje_enviado = fake(chat_id=10, message_id=30)
    update = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=fake(reply_text=AsyncMock(return_value=mensaje_enviado)),
    )
    context = fake(
        args=['leche'],
        user_data={},
        bot=fake(edit_message_text=AsyncMock()),
    )
    with patch.object(
            texto, 'listar_productos_similares',
            return_value=[{
                'id_producto': 8,
                'nombre_estandar': 'Leche',
                'unidad_base': 'l',
            }]) as buscar:
        ejecutar(texto.cmd_buscar_producto(update, context))

    buscar.assert_called_once_with('leche', 5)
    assert context.bot.edit_message_text.await_args.kwargs['text'] == (
        'Selecciona el producto:'
    )


def test_busqueda_sin_resultados_permite_intentar_de_nuevo():
    mensaje_enviado = fake(chat_id=10, message_id=30)
    update_comando = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=fake(reply_text=AsyncMock(return_value=mensaje_enviado)),
    )
    context = fake(
        args=[],
        user_data={},
        bot=fake(edit_message_text=AsyncMock()),
    )
    ejecutar(texto.cmd_buscar_producto(update_comando, context))
    update_texto = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=fake(text='agua', chat_id=10, reply_text=AsyncMock()),
    )
    productos = [{
        'id_producto': 9,
        'nombre_estandar': 'Agua mineral',
        'unidad_base': 'l',
    }]
    with patch.object(
            texto, 'listar_productos_similares',
            side_effect=[[], productos]) as buscar:
        ejecutar(texto.manejar_texto_menu(update_texto, context))
        primer_resultado = context.bot.edit_message_text.await_args.kwargs
        assert 'Escribe otro nombre para buscar.' in primer_resultado['text']
        assert context.user_data['menu_busqueda_producto']['etapa'] == 'esperando'

        update_texto.message.text = 'agua mineral'
        ejecutar(texto.manejar_texto_menu(update_texto, context))

    assert buscar.call_count == 2
    assert context.user_data['menu_busqueda_producto']['etapa'] == 'resultados'


def test_busqueda_no_intercepta_texto_de_otro_flujo_activo():
    update = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=fake(
            text='producto',
            chat_id=10,
            reply_text=AsyncMock(),
        ),
    )
    context = fake(
        user_data={
            'menu_busqueda_producto': {
                'etapa': 'esperando',
                'chat_id': 10,
            },
            'compra_manual': {'stage': 'await_field'},
        },
        bot=fake(edit_message_text=AsyncMock()),
    )
    with patch.object(texto, 'listar_productos_similares') as buscar:
        ejecutar(texto.manejar_texto_menu(update, context))

    buscar.assert_not_called()
    update.message.reply_text.assert_not_awaited()
    context.bot.edit_message_text.assert_not_awaited()


def test_seleccion_simple_muestra_producto_y_unidad_guardados():
    estado = {
        'tipo': 'producto',
        'origen': 'comando',
        'etapa': 'resultados',
        'token': 'token123',
        'chat_id': 10,
        'message_id': 20,
        'expira_en': time.time() + 300,
        'resultados': [{
            'id_producto': 7,
            'nombre_estandar': 'Leche entera',
            'unidad_base': 'l',
        }],
    }
    update, query = update_callback('m:busqueda:seleccionar:token123:7')
    context = fake(user_data={'menu_busqueda_producto': estado})

    ejecutar(menu.manejar_callback_menu(update, context))

    query.edit_message_text.assert_awaited_once()
    assert query.edit_message_text.await_args.args[0] == (
        'Producto: Leche entera\nUnidad base: l'
    )
    assert query.edit_message_text.await_args.kwargs[
        'reply_markup'
    ].inline_keyboard[-1][0].text == '⬅️ Volver'


def test_mas_barato_usa_el_id_elegido_y_muestra_el_precio():
    estado = {
        'tipo': 'barato',
        'origen': 'estadisticas',
        'etapa': 'resultados',
        'token': 'token456',
        'chat_id': 10,
        'message_id': 20,
        'expira_en': time.time() + 300,
        'resultados': [
            {
                'id_producto': 7,
                'nombre_estandar': 'Leche entera',
                'unidad_base': 'l',
            },
            {
                'id_producto': 9,
                'nombre_estandar': 'Leche sin lactosa',
                'unidad_base': 'l',
            },
        ],
    }
    update, query = update_callback(
        'm:busqueda:seleccionar:token456:9')
    context = fake(user_data={'menu_busqueda_producto': estado})
    precio = {
        'establecimiento': 'Tienda',
        'precio_por_base': 1.25,
        'fecha_hora': datetime(2026, 5, 3),
    }
    with patch.object(
            texto, 'precio_mas_barato_por_base',
            return_value=precio) as buscar:
        ejecutar(menu.manejar_callback_menu(update, context))

    buscar.assert_called_once_with(9, 'l')
    respuesta = query.edit_message_text.await_args.args[0]
    assert respuesta.startswith('Producto: Leche sin lactosa\n')
    assert 'Tienda · 1,25 €/l · 3 may' in respuesta
    assert 'no son ofertas actuales' in respuesta
    assert query.edit_message_text.await_args.kwargs[
        'reply_markup'
    ].inline_keyboard[-1][0].text == '⬅️ Volver'


def test_boton_de_busqueda_caducado_se_rechaza():
    estado = {
        'tipo': 'barato',
        'etapa': 'resultados',
        'token': 'expirado',
        'chat_id': 10,
        'message_id': 20,
        'expira_en': time.time() - 1,
        'resultados': [{'id_producto': 7}],
    }
    update, query = update_callback(
        'm:busqueda:seleccionar:expirado:7')
    context = fake(user_data={'menu_busqueda_producto': estado})

    ejecutar(menu.manejar_callback_menu(update, context))

    query.answer.assert_awaited_once_with(
        'Esta búsqueda ha caducado.', show_alert=True,
    )
    query.edit_message_text.assert_not_awaited()
    assert 'menu_busqueda_producto' not in context.user_data


def test_boton_de_otra_busqueda_o_chat_se_rechaza():
    estado = {
        'tipo': 'barato',
        'etapa': 'resultados',
        'token': 'token789',
        'chat_id': 10,
        'message_id': 20,
        'expira_en': time.time() + 300,
        'resultados': [{'id_producto': 7}],
    }
    update, query = update_callback(
        'm:busqueda:seleccionar:token789:7')
    query.message.chat_id = 11
    context = fake(user_data={'menu_busqueda_producto': estado})

    ejecutar(menu.manejar_callback_menu(update, context))

    query.answer.assert_awaited_once_with(
        'Esta búsqueda ya no está disponible.', show_alert=True,
    )
    query.edit_message_text.assert_not_awaited()
    assert context.user_data['menu_busqueda_producto'] is estado
