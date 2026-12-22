from unittest.mock import MagicMock, patch

from src.servicios import pendientes
from src.servicios import tickets


def test_clasificar_pendientes_no_llama_a_la_ia_si_no_queda_nada():
    with (
        patch.object(
            pendientes, 'listar_lineas_pendientes', return_value=[],
        ),
        patch.object(pendientes, 'clasificar_lineas') as clasificar_lineas,
    ):
        resultado = pendientes.clasificar_pendientes()

    assert resultado == {
        'grupos_procesados': 0,
        'lineas_asignadas': 0,
        'grupos_fallidos': 0,
    }
    clasificar_lineas.assert_not_called()


def test_procesar_ticket_asigna_alias_similar_sin_dejar_linea_pendiente():
    datos_ticket = {
        'establecimiento': 'Gadis Lugo',
        'tipo_establecimiento': 'supermercado',
        'importe_total': 2.0,
        'lineas': [{
            'nombre_original_ticket': 'moras',
            'cantidad': 1,
            'unidad_medida': 'ud',
            'importe_linea': 2.0,
        }],
    }
    cursor = MagicMock()
    conexion = MagicMock()
    conexion.cursor.return_value.__enter__.return_value = cursor
    conexion_contexto = MagicMock()
    conexion_contexto.__enter__.return_value = conexion

    with (
        patch.object(
            tickets, 'obtener_id_transaccion_por_hash', return_value=None,
        ),
        patch.object(tickets, 'extraer_ticket', return_value=datos_ticket),
        patch.object(tickets, 'insertar_establecimiento', return_value=4),
        patch.object(tickets, 'existe_transaccion', return_value=False),
        patch.object(tickets, 'insertar_transaccion', return_value=20),
        patch.object(tickets, 'insertar_linea') as insertar_linea,
        patch.object(
            tickets, 'buscar_producto_por_alias', return_value=None,
        ) as buscar_exacto,
        patch.object(
            tickets, 'buscar_producto_por_alias_similar',
            return_value=(7, 12),
        ) as buscar_similar,
        patch.object(
            tickets, 'gestionar_conexion', return_value=conexion_contexto,
        ),
    ):
        resultado = tickets.procesar_ticket('imagen-codificada')

    buscar_exacto.assert_called_once_with('moras', 4)
    buscar_similar.assert_called_once_with('moras', 4)
    insertar_linea.assert_called_once()
    assert insertar_linea.call_args.kwargs['id_producto'] == 7
    assert insertar_linea.call_args.kwargs['id_alias'] == 12
    assert resultado['lineas_sin_producto'] == 0
