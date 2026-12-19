import asyncio
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from src.bot import menu
from config.settings import settings
from src.bot.handlers import pendientes_listas
from src.bot.menu_handlers import acciones, texto


def ejecutar(coro: Any) -> Any:
    return asyncio.run(coro)


def fake(**atributos: Any) -> Any:
    return SimpleNamespace(**atributos)


def update_callback(
        dato: str, user_id: int | None = None) -> tuple[Any, Any]:
    query = fake(
        data=dato,
        message=fake(chat_id=10, message_id=20, reply_photo=AsyncMock()),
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
        'm:stats', 'm:verify', 'm:classify', 'm:review', 'm:compra', 'm:help',
    ]
    assert [fila[0].text for fila in botones][-2:] == [
        '🛒 Registrar compra', '❓ Ayuda',
    ]


def test_submenu_verificacion_muestra_opciones_en_orden():
    update, query = update_callback('m:verify')
    ejecutar(menu.manejar_callback_menu(update, fake(user_data={})))

    botones = query.edit_message_text.await_args.kwargs[
        'reply_markup'
    ].inline_keyboard
    assert [fila[0].text for fila in botones] == [
        '🏷️ Alias',
        '✏️ Editar productos',
        '📏 Sin medida',
        '📦 Pendientes de productos',
        '🏠 Menú',
    ]
    assert [fila[0].callback_data for fila in botones] == [
        'm:verify:alias',
        'm:products',
        'm:sin_medida',
        'm:verify:producto',
        'm:home',
    ]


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
        '🏠 Menú', '⬅️ Volver',
    ]
    assert [[boton.callback_data for boton in fila]
            for fila in teclado.inline_keyboard][-1] == ['m:home', 'd:list']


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
        '🏠 Menú', '⬅️ Volver',
    ]
    assert [[boton.callback_data for boton in fila]
            for fila in teclado.inline_keyboard][-1] == [
        'm:home', 'sm:list:2',
    ]


def test_submenu_estadisticas_incluye_opciones_y_boton_menu():
    update, query = update_callback('m:stats')
    ejecutar(menu.manejar_callback_menu(update, fake(user_data={})))
    texto = query.edit_message_text.await_args.args[0]
    kwargs = query.edit_message_text.await_args.kwargs
    assert texto == 'Estadísticas:'
    botones = kwargs['reply_markup'].inline_keyboard
    assert [fila[0].callback_data for fila in botones] == [
        'm:expense', 'm:category', 'm:store', 'm:price', 'm:home',
    ]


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
        'm:per:cat:0', 'm:per:cat:3', 'm:per:cat:6', 'm:per:cat:12', 'm:stats',
    ]


def test_clasificar_reutiliza_el_resumen_del_comando():
    update, query = update_callback('m:classify')
    with patch.object(acciones, '_clasificar_y_resumir',
               AsyncMock(return_value='Resumen mock')) as clasificar:
        ejecutar(menu.manejar_callback_menu(update, fake(user_data={})))
    clasificar.assert_awaited_once_with()
    assert query.edit_message_text.await_args.args[0] == 'Resumen mock'
    assert query.edit_message_text.await_args.kwargs['reply_markup'].inline_keyboard[0][0].callback_data == 'm:home'


def test_precio_del_menu_reutiliza_consulta_y_vuelve_al_menu():
    estado = {
        'expira_en': time.time() + 300, 'chat_id': 10, 'message_id': 20,
    }
    context = fake(
        user_data={'menu_precio': estado},
        bot=fake(edit_message_text=AsyncMock()),
    )
    update = fake(
        effective_user=fake(id=settings.TELEGRAM_USER_ID),
        message=fake(text='Leche'),
    )
    with patch.object(texto, '_consultar_precio',
               AsyncMock(return_value='Precio encontrado')) as precio:
        ejecutar(menu.manejar_texto_menu(update, context))
    precio.assert_awaited_once_with('Leche')
    args = context.bot.edit_message_text.await_args.kwargs
    assert args['text'] == 'Precio encontrado'
    assert args['reply_markup'].inline_keyboard[0][0].callback_data == 'm:home'
    assert 'menu_precio' not in context.user_data
