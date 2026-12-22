import asyncio
import time
from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from config.settings import settings
from src.bot.handlers import (
    compra,
    pendientes_callbacks,
    pendientes_listas,
    pendientes_texto,
    tickets,
)
from src.database import transacciones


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
    assert 'Puedes retomarla en Menú → Verificación → Sin medida.' in texto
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
    assert 'Puedes retomarla en Menú → Verificación → Sin medida.' in (
        query.edit_message_text.await_args.args[0]
    )
    aplicar.assert_not_called()


def test_dejar_de_pedir_medida_solo_persiste_tras_confirmar():
    context = fake(user_data={
        'sin_medida_lista': {
            'pagina': 0,
            'chat_id': 1,
            'message_id': 2,
            'expira_en': time.time() + 300,
        },
    })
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
        'nombre_original_ticket': 'pechuga',
        'importe_linea': 6.25,
        'id_producto': 55,
        'unidad_base': 'kg',
        'unidad_base_producto': 'kg',
        'unidades_compatibles': ['kg', 'g'],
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
        assert 'Importe pagado: 6,25 €' in texto_unidad
        assert '€/kg, €/l o €/ud' in texto_unidad
        teclado = context.bot.edit_message_text.await_args.kwargs[
            'reply_markup'
        ]
        assert [boton.text for boton in teclado.inline_keyboard[0]] == [
            'kg', 'g',
        ]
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


def _ticket_revision_falso() -> dict[str, Any]:
    return {
        'id_transaccion': 77,
        'fecha_hora': '2026-12-22 10:00',
        'importe_total': Decimal('0.00'),
        'hash_ticket': 'hash-original',
        'nombre_establecimiento': 'Comercio ficticio',
        'lineas': [{
            'id_linea': 501,
            'nombre_original_ticket': 'boqueron',
            'cantidad': Decimal('1.000'),
            'unidad_medida': 'ud',
            'importe_linea': Decimal('0.00'),
            'cantidad_medida': None,
            'unidad_base': None,
            'precio_por_base': None,
        }],
    }


def _estado_lista_tickets() -> dict[str, Any]:
    return {
        'offset': 0,
        'chat_id': 1,
        'message_id': 2,
        'expira_en': time.time() + 300,
    }


def test_ticket_revision_abre_detalle_con_importes_y_lineas():
    ticket = _ticket_revision_falso()
    update, query = callback('rt:open:77')
    context = fake(user_data={
        'tickets_revision_lista': _estado_lista_tickets(),
    }, bot=fake(edit_message_text=AsyncMock()))

    with (
        patch.object(
            tickets, 'listar_transacciones_revisar',
            return_value=[{'id_transaccion': 77}],
        ),
        patch.object(
            tickets, 'obtener_ticket_revision', return_value=ticket,
        ),
    ):
        ejecutar(tickets.manejar_callback_revision_ticket(update, context))

    texto = query.edit_message_text.await_args.args[0]
    assert 'Comercio: Comercio ficticio' in texto
    assert 'Total guardado: 0,00 €' in texto
    assert 'Suma de líneas: 0,00 €' in texto
    assert 'Diferencia: 0,00 €' in texto
    assert 'boqueron' in texto


def test_ticket_revision_guarda_total_cero_sin_crear_otra_transaccion():
    ticket = _ticket_revision_falso()
    resultado = {
        'importe_total': Decimal('0.00'),
        'suma_lineas': Decimal('0.00'),
        'diferencia': Decimal('0.00'),
        'estado': 'ok',
    }
    context = fake(
        user_data={
            'tickets_revision_lista': _estado_lista_tickets(),
        },
        bot=fake(edit_message_text=AsyncMock()),
    )
    update, _query = callback('rt:open:77')
    with (
        patch.object(
            tickets, 'listar_transacciones_revisar',
            return_value=[{'id_transaccion': 77}],
        ),
        patch.object(tickets, 'obtener_ticket_revision', return_value=ticket),
        patch.object(
            tickets, 'corregir_ticket_revision', return_value=resultado,
        ) as guardar,
    ):
        ejecutar(tickets.manejar_callback_revision_ticket(update, context))
        update, _query = callback('rt:field:total:77')
        ejecutar(tickets.manejar_callback_revision_ticket(update, context))
        texto = fake(
            effective_user=fake(id=settings.TELEGRAM_USER_ID),
            message=fake(text='0,00', chat_id=1),
        )
        ejecutar(tickets.manejar_texto_revision_ticket(texto, context))
        update, query = callback('rt:save:77')
        ejecutar(tickets.manejar_callback_revision_ticket(update, context))

    guardar.assert_called_once_with(77, Decimal('0.00'), [])
    assert context.user_data == {}
    assert 'Corrección guardada' in query.edit_message_text.await_args.args[0]
    assert ticket['hash_ticket'] == 'hash-original'


def test_cancelar_vista_previa_del_ticket_no_guarda():
    ticket = _ticket_revision_falso()
    context = fake(
        user_data={
            'tickets_revision_lista': _estado_lista_tickets(),
        },
        bot=fake(edit_message_text=AsyncMock()),
    )
    with (
        patch.object(
            tickets, 'listar_transacciones_revisar',
            return_value=[{'id_transaccion': 77}],
        ),
        patch.object(tickets, 'obtener_ticket_revision', return_value=ticket),
        patch.object(tickets, 'corregir_ticket_revision') as guardar,
    ):
        update, _query = callback('rt:open:77')
        ejecutar(tickets.manejar_callback_revision_ticket(update, context))
        update, _query = callback('rt:field:total:77')
        ejecutar(tickets.manejar_callback_revision_ticket(update, context))
        texto = fake(
            effective_user=fake(id=settings.TELEGRAM_USER_ID),
            message=fake(text='4,00', chat_id=1),
        )
        ejecutar(tickets.manejar_texto_revision_ticket(texto, context))
        update, query = callback('rt:cancel:77')
        ejecutar(tickets.manejar_callback_revision_ticket(update, context))

    guardar.assert_not_called()
    estado = context.user_data['ticket_revision']
    assert 'importe_total' not in estado
    assert 'Edición cancelada' in query.edit_message_text.await_args.args[0]


def test_ticket_rechaza_boton_de_otra_lista():
    context = fake(user_data={}, bot=fake(edit_message_text=AsyncMock()))
    update, query = callback('rt:open:77')

    with patch.object(tickets, 'obtener_ticket_revision') as obtener:
        ejecutar(tickets.manejar_callback_revision_ticket(update, context))

    query.answer.assert_awaited_once_with(
        'La lista caducó. Abre Menú → Tickets → Revisar.',
        show_alert=True,
    )
    obtener.assert_not_called()


def test_buscar_boqueron_reasigna_alias_sin_crear_ni_fusionar():
    estado = {
        'stage': 'detail',
        'tipo': 'alias',
        'id_item': 8,
        'id_producto': 42,
        'alias': 'BAND BOQ 200G',
        'pagina': 0,
        'chat_id': 1,
        'message_id': 2,
        'expira_en': time.time() + 300,
    }
    context = fake(
        user_data={'pendientes_revision': estado},
        bot=fake(edit_message_text=AsyncMock()),
    )
    update, _query = callback('d:product')
    ejecutar(pendientes_callbacks.manejar_callback_pendientes(
        update, context,
    ))
    botones = _query.edit_message_text.await_args.kwargs[
        'reply_markup'
    ].inline_keyboard
    assert botones[0][0].text == '🔎 Buscar producto existente'
    assert botones[1][0].text == 'Crear producto nuevo'

    update, _query = callback('prod:search')
    ejecutar(pendientes_callbacks.manejar_callback_pendientes(
        update, context,
    ))
    buscar_texto = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=fake(text='boquerón', chat_id=1),
    )
    producto = {
        'id_producto': 55,
        'nombre_estandar': 'Boquerón fresco',
        'unidad_base': 'kg',
    }
    with patch.object(
        pendientes_texto,
        'listar_productos_similares',
        return_value=[producto],
    ) as buscar:
        ejecutar(pendientes_texto.manejar_texto_producto(
            buscar_texto, context,
        ))
    buscar.assert_called_once_with('boquerón', 5)
    botones_busqueda = context.bot.edit_message_text.await_args.kwargs[
        'reply_markup'
    ].inline_keyboard
    assert botones_busqueda[0][0].text == 'Boquerón fresco · kg'

    with (
        patch.object(
            pendientes_callbacks, 'obtener_detalle_pendiente',
            return_value=producto,
        ),
        patch.object(
            pendientes_callbacks, '_reasignar_alias_y_recalcular',
        ) as reasignar,
        patch.object(
            pendientes_callbacks, '_mostrar_detalle_pendiente', AsyncMock(),
        ),
        patch.object(
            pendientes_callbacks, 'crear_producto_revision',
        ) as crear,
        patch.object(pendientes_callbacks, 'fusionar_productos') as fusionar,
    ):
        update, _query = callback('prod:select:55')
        ejecutar(pendientes_callbacks.manejar_callback_pendientes(
            update, context,
        ))

    reasignar.assert_called_once_with(8, 55)
    crear.assert_not_called()
    fusionar.assert_not_called()


def test_medida_rechaza_unidad_incompatible_con_producto():
    contexto = fake(user_data={
        'medida_actual': {
            'id_transaccion': 17,
            'id_linea': 23,
            'unidad_base': 'kg',
            'cantidad': 0.5,
            'stage': 'await_unit',
            'expira_en': time.time() + 300,
        },
    })
    update, query = callback('med:unit:17:23:l')
    with patch.object(compra, 'aplicar_medida_linea') as aplicar:
        ejecutar(compra._manejar_callback_medida(
            query, contexto, update.callback_query.data.split(':'),
        ))

    query.answer.assert_awaited_once_with('Unidad no válida.', show_alert=True)
    aplicar.assert_not_called()


def test_linea_sin_producto_explica_bloqueo_y_no_ofrece_medida():
    linea = {
        'id_linea': 23,
        'id_producto': None,
        'id_alias': None,
        'nombre_original_ticket': 'BAND BOQ 200G',
        'nombre_producto': None,
        'unidad_base_producto': None,
        'importe_linea': Decimal('2.50'),
        'establecimiento': 'Comercio ficticio',
        'fecha_ticket': '2026-12-22',
    }
    contexto = fake(user_data={
        'sin_medida_lista': {
            'pagina': 0,
            'chat_id': 1,
            'message_id': 2,
            'expira_en': time.time() + 300,
        },
    })
    update, query = callback('sm:new:23')
    with (
        patch.object(
            compra, 'obtener_linea_sin_medida', return_value=linea,
        ),
        patch.object(
            pendientes_listas,
            'obtener_linea_sin_medida',
            return_value=linea,
        ),
    ):
        ejecutar(compra._manejar_callback_sin_medida(
            query, contexto, update.callback_query.data.split(':'),
        ))

    query.answer.assert_awaited_once()
    texto = query.edit_message_text.await_args.args[0]
    teclado = query.edit_message_text.await_args.kwargs['reply_markup']
    assert 'No hay un producto vinculado' in texto
    assert all(
        boton.callback_data != 'sm:new:23'
        for fila in teclado.inline_keyboard
        for boton in fila
    )


def test_linea_sin_medida_rechaza_callback_sin_vista_activa():
    contexto = fake(user_data={})
    update, query = callback('sm:skipyes:23')
    with patch.object(compra, 'descartar_medida_linea') as descartar:
        ejecutar(compra._manejar_callback_sin_medida(
            query, contexto, update.callback_query.data.split(':'),
        ))

    query.answer.assert_awaited_once_with(
        'Esta lista ya no está activa. Abre de nuevo Sin medida.',
        show_alert=True,
    )
    descartar.assert_not_called()


def test_resuelve_ultima_fila_paginada_sin_ocultar_otra_linea():
    lineas_restantes = [
        {'id_linea': id_linea} for id_linea in range(1, 6)
    ]

    def listar(offset: int, limite: int) -> list[dict[str, Any]]:
        return [] if offset == 5 else lineas_restantes

    with patch.object(
        pendientes_listas,
        'listar_lineas_sin_medida_todas',
        side_effect=listar,
    ):
        filas, pagina, hay_siguiente = ejecutar(
            pendientes_listas._obtener_pagina_sin_medida(1),
        )

    assert pagina == 0
    assert [fila['id_linea'] for fila in filas] == [1, 2, 3, 4, 5]
    assert 6 not in [fila['id_linea'] for fila in filas]
    assert hay_siguiente is False


@pytest.mark.parametrize(
    (
        'importe_total', 'estado_esperado', 'cantidad_actual',
        'medida_actual', 'unidad_base_actual', 'medida_esperada',
    ),
    [
        (
            Decimal('0.05'), 'ok', Decimal('1.000'), None, None,
            Decimal('0.1'),
        ),
        (
            Decimal('0.06'), 'revisar', Decimal('1.000'), None, None,
            Decimal('0.1'),
        ),
        (
            Decimal('0.05'), 'ok', Decimal('100.000'),
            Decimal('0.400'), 'kg', Decimal('0.4'),
        ),
    ],
)
def test_guardar_revision_es_atomico_y_recalcula_medidas(
        importe_total: Decimal,
        estado_esperado: str,
        cantidad_actual: Decimal,
        medida_actual: Decimal | None,
        unidad_base_actual: str | None,
        medida_esperada: Decimal) -> None:
    class CursorRevision:
        def __init__(self) -> None:
            self.consultas: list[tuple[str, tuple[Any, ...]]] = []
            self.respuestas = iter([
                (77,),
                ('kg', 'variable', None, None),
                (Decimal('0.00'),),
            ])
            self.linea_actual = (
                501, 7, 9, False, cantidad_actual, 'g',
                medida_actual, unidad_base_actual,
            )
            self.rowcount = 1

        def execute(
                self, consulta: str, parametros: tuple[Any, ...] = ()) -> None:
            self.consultas.append((consulta, parametros))

        def fetchone(self) -> tuple[Any, ...]:
            return next(self.respuestas)

        def fetchall(self) -> list[tuple[Any, ...]]:
            return [self.linea_actual]

    cursor = CursorRevision()
    conexiones = {'cantidad': 0}

    class Conexion:
        @contextmanager
        def cursor(self):
            yield cursor

    @contextmanager
    def gestionar():
        conexiones['cantidad'] += 1
        yield Conexion()

    with patch.object(transacciones, 'gestionar_conexion', gestionar):
        resultado = transacciones.guardar_revision_ticket(
            77,
            importe_total,
            [{
                'id_linea': 501,
                'nombre_original_ticket': 'boquerón',
                'cantidad': Decimal('100.000'),
                'unidad_medida': 'g',
                'importe_linea': Decimal('0.00'),
            }],
            Decimal('0.05'),
        )

    assert conexiones['cantidad'] == 1
    assert resultado is not None
    assert resultado['estado'] == estado_esperado
    assert cursor.consultas[0][0].count('FOR UPDATE') == 1
    sql_linea, parametros_linea = next(
        (sql, params) for sql, params in cursor.consultas
        if 'UPDATE kina.lineas_ticket' in sql
    )
    assert 'cantidad_medida = %s' in sql_linea
    assert 'unidad_base = %s' in sql_linea
    assert Decimal(str(parametros_linea[5])) == medida_esperada
    assert parametros_linea[6] == 'kg'
    sql_transaccion = next(
        sql for sql, _params in cursor.consultas
        if 'UPDATE kina.transacciones' in sql
    )
    assert 'hash_ticket' not in sql_transaccion
    assert all(
        not any(operacion in sql for operacion in ('INSERT', 'DELETE'))
        for sql, _parametros in cursor.consultas
    )
