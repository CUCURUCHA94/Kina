import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.main import manejar_error


def ejecutar(coro):
    return asyncio.run(coro)


def test_error_handler_no_lanza_con_update_none():
    context = SimpleNamespace(error=RuntimeError('error interno'))
    with patch('src.main.logger.exception'):
        ejecutar(manejar_error(None, context))


def test_error_handler_no_lanza_con_update_de_otro_usuario():
    update = SimpleNamespace(
        effective_user=SimpleNamespace(id=123),
        effective_chat=SimpleNamespace(id=123),
    )
    context = SimpleNamespace(
        error=RuntimeError('error interno'),
        bot=SimpleNamespace(send_message=AsyncMock()),
    )
    with patch('src.main.logger.exception'):
        ejecutar(manejar_error(update, context))
    context.bot.send_message.assert_not_awaited()
