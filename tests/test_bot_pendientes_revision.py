import asyncio
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from src.bot.handlers import pendientes_callbacks, pendientes_texto
from src.bot.formateo import lista_pendientes_con_ids
from config.settings import settings


def ejecutar(coro: Any) -> Any:
    return asyncio.run(coro)


def fake(**atributos: Any) -> Any:
    return SimpleNamespace(**atributos)


def update_callback(dato: str, user_id: int) -> tuple[Any, Any]:
    query = fake(
        data=dato,
        message=fake(chat_id=1, message_id=2),
        answer=AsyncMock(),
        edit_message_text=AsyncMock(),
    )
    return fake(
        callback_query=query,
        effective_user=fake(id=user_id),
    ), query


def test_volver_desde_tarjeta_regresa_a_lista_en_misma_pagina():
    estado = {
        'stage': 'detail', 'tipo': 'producto', 'id_item': 42,
        'pagina': 3, 'expira_en': time.time() + 300,
    }
    context = fake(user_data={'pendientes_revision': estado})
    update, _query = update_callback('d:list', settings.TELEGRAM_USER_ID)
    mostrar = AsyncMock()
    with patch.object(pendientes_callbacks, '_mostrar_lista_pendientes', mostrar):
        ejecutar(pendientes_callbacks.manejar_callback_pendientes(update, context))
    mostrar.assert_awaited_once_with(_query, 3, 'producto')


def test_callback_renombrar_producto_abre_entrada_de_texto():
    estado = {
        'stage': 'detail', 'tipo': 'alias', 'id_item': 8,
        'id_producto': 42, 'pagina': 0,
        'chat_id': 1, 'message_id': 2,
        'expira_en': time.time() + 300,
    }
    context = fake(user_data={'pendientes_revision': estado})
    update, query = update_callback(
        'd:rename_product', settings.TELEGRAM_USER_ID,
    )
    ejecutar(pendientes_callbacks.manejar_callback_pendientes(update, context))
    assert estado['stage'] == 'await_rename_product'
    query.edit_message_text.assert_awaited_once()
    await_args = query.edit_message_text.await_args
    assert await_args is not None
    assert 'nuevo nombre' in await_args.args[0].lower()


def test_callback_fusion_producto_escribir_otro_activa_entrada_texto():
    estado = {
        'stage': 'merge_product_select', 'tipo': 'producto', 'id_item': 42,
        'pagina': 0, 'chat_id': 1, 'message_id': 2,
        'expira_en': time.time() + 300,
    }
    context = fake(user_data={'pendientes_revision': estado})
    update, query = update_callback(
        'mergeprod:other', settings.TELEGRAM_USER_ID,
    )
    ejecutar(pendientes_callbacks.manejar_callback_pendientes(update, context))
    assert estado['stage'] == 'await_merge_product_name'
    await_args = query.edit_message_text.await_args
    assert await_args is not None
    assert 'nombre del producto destino' in await_args.args[0]


def test_callback_fusion_sin_producto_registra_aviso_y_termina_sin_editar():
    estado = {
        'stage': 'detail', 'tipo': 'producto', 'id_item': 42,
        'pagina': 0, 'expira_en': time.time() + 300,
    }
    context = fake(user_data={'pendientes_revision': estado})
    update, query = update_callback(
        'd:merge', settings.TELEGRAM_USER_ID,
    )
    with (
        patch.object(pendientes_callbacks, 'obtener_detalle_pendiente', return_value=None),
        patch.object(pendientes_callbacks.logger, 'warning') as aviso,
    ):
        ejecutar(pendientes_callbacks.manejar_callback_pendientes(update, context))
    aviso.assert_called_once()
    query.edit_message_text.assert_not_awaited()


def test_titulo_de_lista_indica_si_son_alias_o_productos():
    texto_alias, _ = lista_pendientes_con_ids([{
        'tipo': 'alias', 'id_alias': 1, 'alias': 'leche',
        'nombre_estandar': 'leche', 'unidad_base': 'l',
    }])
    texto_producto, _ = lista_pendientes_con_ids([{
        'tipo': 'producto', 'id_producto': 2,
        'nombre_estandar': 'pan', 'unidad_base': 'ud',
    }])
    assert texto_alias.startswith('Alias pendientes de verificar')
    assert texto_producto.startswith('Productos pendientes de verificar')


def test_texto_crea_categoria_y_la_asigna_al_producto():
    estado = {
        'stage': 'await_new_category', 'tipo': 'producto', 'id_item': 42,
        'id_producto': 42, 'pagina': 0,
        'chat_id': 1, 'message_id': 2,
        'category_creation_return_stage': 'category_edit',
        'expira_en': time.time() + 300,
    }
    context = fake(user_data={'pendientes_revision': estado})
    update = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=fake(text='Despensa'),
    )
    mostrar = AsyncMock()
    with (
        patch.object(
            pendientes_texto,
            'crear_categoria',
            MagicMock(return_value=(5, True)),
        ) as crear,
        patch.object(
            pendientes_texto,
            'actualizar_categoria_producto',
            MagicMock(return_value=True),
        ) as asignar,
        patch.object(pendientes_texto, '_mostrar_detalle_por_mensaje', mostrar),
    ):
        ejecutar(pendientes_texto.manejar_texto_producto(update, context))
    crear.assert_called_once_with('Despensa')
    asignar.assert_called_once_with(42, 5)
    mostrar.assert_awaited_once_with(context, estado)


def test_texto_renombra_producto_y_avisa_si_ya_existe():
    estado = {
        'stage': 'await_rename_product', 'tipo': 'producto', 'id_item': 42,
        'id_producto': 42, 'pagina': 0,
        'chat_id': 1, 'message_id': 2,
        'expira_en': time.time() + 300,
    }
    context = fake(user_data={'pendientes_revision': estado})
    update = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=fake(text='Nuevo nombre'),
    )
    mostrar = AsyncMock()
    with (
        patch.object(
            pendientes_texto,
            'renombrar_producto',
            MagicMock(return_value='duplicado'),
        ) as renombrar,
        patch.object(pendientes_texto, '_mostrar_detalle_por_mensaje', mostrar),
    ):
        ejecutar(pendientes_texto.manejar_texto_producto(update, context))
    renombrar.assert_called_once_with(42, 'nuevo nombre')
    mostrar.assert_awaited_once()
    await_args = mostrar.await_args
    assert await_args is not None
    assert 'ya existe' in await_args.args[2].lower()
