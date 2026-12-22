"""Pruebas de recuperación de tickets pendientes al reiniciar"""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from contextlib import contextmanager
from typing import Any
from unittest.mock import MagicMock, patch
#--| Mis imports
from src import main as bot_main
from src.database.tickets_pendientes import recuperar_procesando
from src.database.transacciones import obtener_id_transaccion_por_hash
from src.servicios.tickets_pendientes import (
    procesar_pendiente,
    reintentar_pendientes,
)


## -- ## -- ## -- ## --| HELPERS |-- ## -- ## -- ## -- ##
#----| Simular conexión y cursor de base de datos
def _mock_conexion(cursor: MagicMock) -> Any:
    conexion = MagicMock()
    conexion.cursor.return_value.__enter__.return_value = cursor

    @contextmanager
    def _gestionar():
        yield conexion

    return _gestionar


## -- ## -- ## -- ## --| TESTS |-- ## -- ## -- ## -- ##
#----| Reinicio antes de guardar: recupera procesando sin tocar intentos
def test_recuperar_procesando_devuelve_a_pendiente_sin_reiniciar_intentos():
    cursor = MagicMock()
    cursor.rowcount = 2

    with patch(
        'src.database.tickets_pendientes.gestionar_conexion',
        _mock_conexion(cursor),
    ):
        recuperados = recuperar_procesando()

    assert recuperados == 2
    sql_ejecutado = cursor.execute.call_args[0][0]
    assert "SET estado = 'pendiente'" in sql_ejecutado
    assert "WHERE estado = 'procesando'" in sql_ejecutado
    assert 'intentos' not in sql_ejecutado.lower()


#----| Arranque llama a recuperar_procesando antes del job y polling
def test_main_recupera_procesando_antes_de_job_y_polling():
    orden: list[str] = []
    aplicacion = MagicMock()
    aplicacion.job_queue = MagicMock()
    aplicacion.job_queue.run_repeating.side_effect = (
        lambda *args, **kwargs: orden.append('run_repeating')
    )
    aplicacion.run_polling.side_effect = (
        lambda *args, **kwargs: orden.append('run_polling')
    )
    builder = MagicMock()
    builder.token.return_value = builder
    builder.post_init.return_value = builder
    builder.build.return_value = aplicacion

    with patch.object(
        bot_main.Application, 'builder', return_value=builder,
    ), patch.object(
        bot_main,
        'recuperar_procesando',
        side_effect=lambda: orden.append('recuperar_procesando') or 1,
    ), patch.object(bot_main.logger, 'info'):
        bot_main.main()

    assert orden == ['recuperar_procesando', 'run_repeating', 'run_polling']
    handlers = [
        llamada.args[0]
        for llamada in aplicacion.add_handler.call_args_list
    ]
    handler_tickets = next(
        handler for handler in handlers
        if handler.callback is bot_main.manejar_callback_revision_ticket
    )
    assert handler_tickets.pattern.match('th:list:0')


#----| Reinicio antes de guardar: el ticket recuperado se reintenta y guarda
def test_reinicio_antes_de_guardar_reintenta_la_foto():
    pendiente = {
        'id_pendiente': 10,
        'telegram_file_id': 'file-abc',
        'fecha_forzada': None,
        'intentos': 1,
    }
    descargar = MagicMock(return_value=b'imagen-ticket')
    resultado_esperado = {
        'id_transaccion': 55,
        'establecimiento': 'mercadona',
        'importe_total': 12.5,
        'lineas_guardadas': 1,
        'lineas_sin_producto': 0,
        'lineas_sin_medida': 0,
        'descuadre': 0.0,
        'estado': 'ok',
    }

    with patch(
        'src.servicios.tickets_pendientes.listar_reintentables',
        return_value=[pendiente],
    ), patch(
        'src.servicios.tickets_pendientes.obtener_pendiente',
        return_value=pendiente,
    ), patch(
        'src.servicios.tickets_pendientes.marcar_procesando',
    ) as mock_procesando, patch(
        'src.servicios.tickets_pendientes.procesar_ticket',
        return_value=resultado_esperado,
    ) as mock_procesar, patch(
        'src.servicios.tickets_pendientes.marcar_procesado',
    ) as mock_procesado:
        resultados = reintentar_pendientes(descargar)

    descargar.assert_called_once_with('file-abc')
    mock_procesando.assert_called_once_with(10)
    mock_procesar.assert_called_once()
    mock_procesado.assert_called_once_with(10, 55)
    assert resultados == [{'id_pendiente': 10, 'resultado': resultado_esperado}]


#----| Reinicio después de guardar: reutiliza id_transaccion sin extraer ni insertar
def test_reinicio_despues_de_guardar_reutiliza_id_sin_gemini_ni_duplicar():
    pendiente = {
        'id_pendiente': 11,
        'telegram_file_id': 'file-dup',
        'fecha_forzada': None,
        'intentos': 0,
    }
    descargar = MagicMock(return_value=b'foto-ya-guardada')
    cursor = MagicMock()
    cursor.fetchone.return_value = (77,)

    with patch(
        'src.servicios.tickets_pendientes.obtener_pendiente',
        return_value=pendiente,
    ), patch(
        'src.servicios.tickets_pendientes.marcar_procesando',
    ), patch(
        'src.servicios.tickets_pendientes.marcar_procesado',
    ) as mock_procesado, patch(
        'src.database.transacciones.gestionar_conexion',
        _mock_conexion(cursor),
    ), patch(
        'src.servicios.tickets.extraer_ticket',
    ) as mock_gemini, patch(
        'src.servicios.tickets.insertar_transaccion',
    ) as mock_insertar:
        resultado = procesar_pendiente(11, descargar)

    assert resultado['duplicado'] is True
    assert resultado['id_transaccion'] == 77
    mock_gemini.assert_not_called()
    mock_insertar.assert_not_called()
    mock_procesado.assert_called_once_with(11, 77)


#----| Consulta por hash devuelve None si no existe
def test_obtener_id_transaccion_por_hash_inexistente():
    cursor = MagicMock()
    cursor.fetchone.return_value = None

    with patch(
        'src.database.transacciones.gestionar_conexion',
        _mock_conexion(cursor),
    ):
        assert obtener_id_transaccion_por_hash('hash-inexistente') is None
