from src.servicios.normalizacion import normalizar_texto


def test_normalizar_texto_quita_tildes_puntuacion_y_espacios_repetidos():
    assert normalizar_texto('  CÁFE--- molido_  ') == 'cafe molido'
