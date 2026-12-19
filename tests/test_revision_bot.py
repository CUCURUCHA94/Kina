import asyncio
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from config.settings import settings
from src.bot.handlers import compra, pendientes_callbacks, pendientes_texto


def ejecutar(coro: Any) -> Any:
    return asyncio.run(coro)


def fake(**atributos: Any) -> Any:
    return SimpleNamespace(**atributos)


def callback(dato: str) -> tuple[Any, Any]:
    query = fake(
        data=dato,
        message=fake(chat_id=1, message_id=2),
        answer=AsyncMock(),
        edit_message_text=AsyncMock(),
    )
    update = fake(
        callback_query=query,
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
    )
    return update, query


def test_aplazar_ultima_linea_indica_como_retomarla():
    user_data = {
        'medidas:17': {
            'pagina': 0,
            'omitidas': [],
            'expira_en': time.time() + 300,
        },
    }
    context = fake(user_data=user_data)
    update, query = callback('med:none:17:23')
    with (
        patch.object(
            compra,
            '_lineas_a_preguntar_por_medida',
            side_effect=[[
                {'id_linea': 23, 'ultima_medida': None},
            ], []],
        ),
        patch.object(compra, 'aplicar_medida_linea') as aplicar,
        patch.object(compra, 'descartar_medida_linea') as descartar,
    ):
        ejecutar(compra._manejar_callback_medida(
            query, context, update.callback_query.data.split(':'),
        ))

    texto = query.edit_message_text.await_args.args[0]
    assert 'No quedan líneas pendientes de medida.' in texto
    assert 'Puedes retomarla en /pendientes → Sin medida.' in texto
    aplicar.assert_not_called()
    descartar.assert_not_called()


def test_cancelar_medida_no_guarda_y_deja_instrucciones():
    user_data = {
        'medida_actual': {
            'id_transaccion': 17,
            'id_linea': 23,
            'cantidad': 0.5,
            'stage': 'await_unit',
            'expira_en': time.time() + 300,
        },
        'medidas:17': {
            'pagina': 0,
            'omitidas': [],
            'expira_en': time.time() + 300,
        },
    }
    context = fake(user_data=user_data)
    update, query = callback('med:cancel:17:23')
    with (
        patch.object(compra, '_lineas_a_preguntar_por_medida', return_value=[]),
        patch.object(compra, 'aplicar_medida_linea') as aplicar,
    ):
        ejecutar(compra._manejar_callback_medida(
            query, context, update.callback_query.data.split(':'),
        ))

    assert 'medida_actual' not in user_data
    assert 'Entrada cancelada.' in query.edit_message_text.await_args.args[0]
    assert 'Puedes retomarla en /pendientes → Sin medida.' in (
        query.edit_message_text.await_args.args[0]
    )
    aplicar.assert_not_called()


def test_dejar_de_pedir_medida_solo_persiste_tras_confirmar():
    context = fake(user_data={})
    fila = {
        'id_linea': 23,
        'id_alias': 4,
        'nombre_original_ticket': 'leche',
        'nombre_producto': 'leche',
    }
    update, query = callback('sm:skip:23')
    with (
        patch.object(
            compra, 'obtener_linea_sin_medida', MagicMock(return_value=fila),
        ),
        patch.object(compra, 'descartar_medida_linea') as descartar,
    ):
        ejecutar(compra._manejar_callback_sin_medida(
            query, context, update.callback_query.data.split(':'),
        ))

    descartar.assert_not_called()
    texto = query.edit_message_text.await_args.args[0]
    teclado = query.edit_message_text.await_args.kwargs['reply_markup']
    assert '¿Dejar de pedir esta medida?' in texto
    assert any(
        boton.callback_data == 'sm:skipyes:23'
        for fila_botones in teclado.inline_keyboard
        for boton in fila_botones
    )

    update, query = callback('sm:skipyes:23')
    with (
        patch.object(
            compra, 'obtener_linea_sin_medida', MagicMock(return_value=fila),
        ),
        patch.object(
            compra, 'descartar_medida_linea', MagicMock(return_value=True),
        ) as descartar,
        patch.object(compra, '_mostrar_lista_sin_medida', AsyncMock()),
    ):
        ejecutar(compra._manejar_callback_sin_medida(
            query, context, update.callback_query.data.split(':'),
        ))

    descartar.assert_called_once_with(23)


def test_cantidad_0_5_se_guarda_solo_al_elegir_kg():
    estado = {
        'id_transaccion': 17,
        'id_linea': 23,
        'nombre_producto': 'pechuga de pollo',
        'stage': 'await_quantity',
        'chat_id': 1,
        'message_id': 2,
        'expira_en': time.time() + 300,
    }
    user_data = {
        'medida_actual': estado,
        'medidas:17': {
            'pagina': 0,
            'omitidas': [],
            'expira_en': time.time() + 300,
        },
    }
    context = fake(
        user_data=user_data,
        bot=fake(edit_message_text=AsyncMock()),
    )
    update = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=fake(text='0,5'),
    )
    with patch.object(compra, 'aplicar_medida_linea') as aplicar:
        ejecutar(pendientes_texto.manejar_texto_producto(update, context))
        assert estado['cantidad'] == 0.5
        assert estado['stage'] == 'await_unit'
        texto_unidad = context.bot.edit_message_text.await_args.kwargs['text']
        assert 'pechuga de pollo' in texto_unidad
        assert '0,5' in texto_unidad
        aplicar.assert_not_called()

        update_callback, query = callback('med:unit:17:23:kg')
        with patch.object(compra, '_mostrar_pagina_medidas', AsyncMock()):
            ejecutar(compra._manejar_callback_medida(
                query,
                context,
                update_callback.callback_query.data.split(':'),
            ))

    aplicar.assert_called_once_with(23, 0.5, 'kg')


def test_producto_nuevo_no_usa_fusion_y_existente_no_se_duplica():
    estado = {
        'stage': 'product_edit',
        'tipo': 'alias',
        'id_item': 8,
        'id_producto': 42,
        'pagina': 0,
        'chat_id': 1,
        'message_id': 2,
        'expira_en': time.time() + 300,
    }
    context = fake(
        user_data={'pendientes_revision': estado},
        bot=fake(edit_message_text=AsyncMock()),
    )
    update, query = callback('prod:other')
    with patch.object(pendientes_callbacks, 'fusionar_productos') as fusionar:
        ejecutar(pendientes_callbacks.manejar_callback_pendientes(
            update, context,
        ))
        assert estado['stage'] == 'await_product_name'
        assert 'producto nuevo' in query.edit_message_text.await_args.args[0]

        entrada = fake(
            effective_user=fake(id=settings.TELEGRAM_USER_ID),
            message=fake(text='leche'),
        )
        with (
            patch.object(
                pendientes_texto, 'buscar_producto_revision',
                MagicMock(return_value=55),
            ),
            patch.object(
                pendientes_texto, 'obtener_detalle_pendiente',
                MagicMock(return_value={'nombre_estandar': 'leche'}),
            ),
            patch.object(
                pendientes_callbacks, 'crear_producto_revision',
            ) as crear,
            patch.object(
                pendientes_callbacks, '_reasignar_alias_y_recalcular',
            ) as reasignar,
        ):
            ejecutar(pendientes_texto.manejar_texto_producto(
                entrada, context,
            ))
            assert estado['stage'] == 'product_existing_confirm'
            mensaje = context.bot.edit_message_text.await_args.kwargs['text']
            assert 'sin crear un duplicado' in mensaje
            reasignar.assert_not_called()
            crear.assert_not_called()

            update, _query = callback('prod:existing:55')
            with patch.object(
                pendientes_callbacks,
                '_mostrar_detalle_pendiente',
                AsyncMock(),
            ):
                ejecutar(pendientes_callbacks.manejar_callback_pendientes(
                    update, context,
                ))
            reasignar.assert_called_once_with(8, 55)
            crear.assert_not_called()
        fusionar.assert_not_called()


def test_volver_de_producto_nuevo_no_crea_ni_reasigna():
    estado = {
        'stage': 'new_unit',
        'tipo': 'alias',
        'id_item': 8,
        'nombre_producto': 'yogur',
        'nombre_categoria': 'Lácteos',
        'pagina': 0,
        'expira_en': time.time() + 300,
    }
    context = fake(user_data={'pendientes_revision': estado})
    update, _query = callback('d:back')
    with (
        patch.object(pendientes_callbacks, 'crear_categoria') as crear_categoria,
        patch.object(
            pendientes_callbacks, 'crear_producto_revision',
        ) as crear_producto,
        patch.object(
            pendientes_callbacks, '_reasignar_alias_y_recalcular',
        ) as reasignar,
        patch.object(
            pendientes_callbacks, '_mostrar_detalle_pendiente', AsyncMock(),
        ),
    ):
        ejecutar(pendientes_callbacks.manejar_callback_pendientes(
            update, context,
        ))

    crear_categoria.assert_not_called()
    crear_producto.assert_not_called()
    reasignar.assert_not_called()


def test_producto_nuevo_se_crea_y_reasigna_al_elegir_unidad():
    estado = {
        'stage': 'new_unit',
        'tipo': 'alias',
        'id_item': 8,
        'nombre_producto': 'yogur',
        'id_categoria': 5,
        'pagina': 0,
        'expira_en': time.time() + 300,
    }
    context = fake(user_data={'pendientes_revision': estado})
    update, _query = callback('unit:kg')
    with (
        patch.object(pendientes_callbacks, 'crear_categoria') as crear_categoria,
        patch.object(
            pendientes_callbacks, 'crear_producto_revision',
            MagicMock(return_value=55),
        ) as crear_producto,
        patch.object(
            pendientes_callbacks, '_reasignar_alias_y_recalcular',
        ) as reasignar,
        patch.object(
            pendientes_callbacks, '_mostrar_detalle_pendiente', AsyncMock(),
        ),
    ):
        ejecutar(pendientes_callbacks.manejar_callback_pendientes(
            update, context,
        ))

    crear_categoria.assert_not_called()
    crear_producto.assert_called_once_with('yogur', 5, 'kg')
    reasignar.assert_called_once_with(8, 55)
