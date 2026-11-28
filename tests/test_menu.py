import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.bot import menu


def ejecutar(coro):
    return asyncio.run(coro)


def update_callback(dato, user_id=None):
    query = SimpleNamespace(
        data=dato,
        message=SimpleNamespace(chat_id=10, message_id=20, reply_photo=AsyncMock()),
        answer=AsyncMock(),
        edit_message_text=AsyncMock(),
    )
    user = (menu.settings.TELEGRAM_USER_ID if user_id is None else user_id)
    return SimpleNamespace(
        callback_query=query,
        effective_user=SimpleNamespace(id=user),
    ), query


def test_menu_principal_solo_se_muestra_al_usuario_autorizado():
    mensaje = SimpleNamespace(reply_text=AsyncMock())
    update = SimpleNamespace(
        effective_user=SimpleNamespace(id=menu.settings.TELEGRAM_USER_ID),
        message=mensaje,
    )
    ejecutar(menu.cmd_menu(update, SimpleNamespace()))
    texto = mensaje.reply_text.await_args.args[0]
    kwargs = mensaje.reply_text.await_args.kwargs
    assert texto.startswith('Men') and texto.endswith('principal:')
    botones = kwargs['reply_markup'].inline_keyboard
    assert [fila[0].callback_data for fila in botones] == [
        'm:stats', 'm:verify', 'm:classify', 'm:review', 'm:help', 'm:compra',
    ]


def test_submenu_estadisticas_incluye_opciones_y_boton_menu():
    update, query = update_callback('m:stats')
    ejecutar(menu.manejar_callback_menu(update, SimpleNamespace(user_data={})))
    texto = query.edit_message_text.await_args.args[0]
    kwargs = query.edit_message_text.await_args.kwargs
    assert texto == 'Estadísticas:'
    botones = kwargs['reply_markup'].inline_keyboard
    assert [fila[0].callback_data for fila in botones] == [
        'm:expense', 'm:category', 'm:store', 'm:price', 'm:home',
    ]


def test_verificacion_abre_la_lista_con_tipo_seleccionado():
    update, query = update_callback('m:verify:alias')
    with patch('src.bot.handler.abrir_pendientes', AsyncMock()) as abrir:
        ejecutar(menu.manejar_callback_menu(update, SimpleNamespace(user_data={})))
    abrir.assert_awaited_once_with(query, 'alias', 0)


def test_estadisticas_muestra_periodos_y_volver_al_submenu():
    update, query = update_callback('m:category')
    ejecutar(menu.manejar_callback_menu(update, SimpleNamespace(user_data={})))
    botones = query.edit_message_text.await_args.kwargs['reply_markup'].inline_keyboard
    assert [fila[0].callback_data for fila in botones] == [
        'm:per:cat:0', 'm:per:cat:3', 'm:per:cat:6', 'm:per:cat:12', 'm:stats',
    ]


def test_clasificar_reutiliza_el_resumen_del_comando():
    update, query = update_callback('m:classify')
    with patch('src.bot.handler._clasificar_y_resumir',
               AsyncMock(return_value='Resumen mock')) as clasificar:
        ejecutar(menu.manejar_callback_menu(update, SimpleNamespace(user_data={})))
    clasificar.assert_awaited_once_with()
    assert query.edit_message_text.await_args.args[0] == 'Resumen mock'
    assert query.edit_message_text.await_args.kwargs['reply_markup'].inline_keyboard[0][0].callback_data == 'm:home'


def test_precio_del_menu_reutiliza_consulta_y_vuelve_al_menu():
    estado = {
        'expira_en': time.time() + 300, 'chat_id': 10, 'message_id': 20,
    }
    context = SimpleNamespace(
        user_data={'menu_precio': estado},
        bot=SimpleNamespace(edit_message_text=AsyncMock()),
    )
    update = SimpleNamespace(
        effective_user=SimpleNamespace(id=menu.settings.TELEGRAM_USER_ID),
        message=SimpleNamespace(text='Leche'),
    )
    with patch('src.bot.handler._consultar_precio',
               AsyncMock(return_value='Precio encontrado')) as precio:
        ejecutar(menu.manejar_texto_menu(update, context))
    precio.assert_awaited_once_with('Leche')
    args = context.bot.edit_message_text.await_args.kwargs
    assert args['text'] == 'Precio encontrado'
    assert args['reply_markup'].inline_keyboard[0][0].callback_data == 'm:home'
    assert 'menu_precio' not in context.user_data
