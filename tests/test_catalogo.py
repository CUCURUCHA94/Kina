import pytest
from unittest.mock import patch, MagicMock

from src.servicios.catalogo import (
    insertar_categoria,
    insertar_producto,
    insertar_alias,
    buscar_producto_por_alias,
)

class MockCursor:
    """Cursor that records executed SQL and allows fake fetch results."""
    def __init__(self):
        self.executed: list[tuple[str, tuple | None]] = []
        self.fetchone_result = None
        self.fetchall_result = None
        self._execute_side_effect = None

    def execute(self, sql, params=None):
        # Allow custom side‑effect (used in alias fallback test)
        if self._execute_side_effect:
            self._execute_side_effect(sql, params)
        else:
            self.executed.append((sql, params))
        # Simulate INSERT ... RETURNING id
        if sql.strip().upper().startswith('INSERT') and 'RETURNING ID' in sql.upper():
            self.fetchone_result = (123,)

    def fetchone(self):
        return self.fetchone_result

    def fetchall(self):
        return self.fetchall_result

    def close(self):
        pass

    def set_execute_side_effect(self, func):
        self._execute_side_effect = func

@pytest.fixture
def mock_db():
    """Patch ``gestionarConexion`` to return a mock connection/cursor pair."""
    mock_cursor = MockCursor()
    mock_conn = MagicMock()
    # context‑manager protocol for ``with gestionarConexion() as conn``
    mock_conn.__enter__.return_value = mock_conn
    mock_conn.__exit__.return_value = None
    # ``with conn.cursor() as cur``
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    with patch('src.db.conexdb.gestionarConexion', return_value=mock_conn):
        yield mock_cursor

# ---------------------------------------------------------------------------
# insertar_categoria
# ---------------------------------------------------------------------------

def test_insertar_categoria_nombre_vacio_retorna_none(mock_db):
    assert insertar_categoria('') is None
    assert mock_db.executed == []

def test_insertar_categoria_exitoso(mock_db):
    assert insertar_categoria('Bebidas') == 123
    sql, params = mock_db.executed[0]
    assert 'INSERT INTO bot_telegram.categorias' in sql.lower()
    assert params == ('Bebidas',)

# ---------------------------------------------------------------------------
# insertar_producto
# ---------------------------------------------------------------------------

def test_insertar_producto_existente_retorna_id(mock_db):
    # Simular que el SELECT devuelve una fila
    mock_db.fetchone_result = (42,)
    assert insertar_producto('Coca Cola', categoria_id=1) == 42
    sql, params = mock_db.executed[0]
    assert 'SELECT id FROM bot_telegram.productos' in sql.lower()
    assert params == ('coca cola',)

def test_insertar_producto_nuevo(mock_db):
    mock_db.fetchone_result = None  # No existe producto previo
    assert insertar_producto('Agua', categoria_id=2) == 123
    assert len(mock_db.executed) == 2
    select_sql, select_params = mock_db.executed[0]
    insert_sql, insert_params = mock_db.executed[1]
    assert 'SELECT id FROM bot_telegram.productos' in select_sql.lower()
    assert select_params == ('agua',)
    assert 'INSERT INTO bot_telegram.productos' in insert_sql.lower()
    # Los parámetros del INSERT deben ser: nombre, verificado, origen, categoria_id
    assert insert_params[0] == 'Agua'
    assert insert_params[1] is False
    assert insert_params[2] == 'ia'
    assert insert_params[3] == 2

# ---------------------------------------------------------------------------
# insertar_alias
# ---------------------------------------------------------------------------

def test_insertar_alias_especifico_precede_generico(mock_db):
    # Primer llamada: alias específico (id_establecimiento = 5)
    mock_db.fetchone_result = None
    assert insertar_alias('pizza', id_establecimiento=5, origen='ia') == 123
    # Segunda llamada: alias genérico (id_establecimiento = None)
    mock_db.fetchone_result = None
    assert insertar_alias('pizza', id_establecimiento=None, origen='ia') == 123
    # Se ejecutaron 4 statements (2 SELECT + 2 INSERT)
    assert len(mock_db.executed) == 4
    _, params_specific = mock_db.executed[0]
    _, params_generic = mock_db.executed[2]
    # El segundo parámetro corresponde a id_establecimiento
    assert params_specific[1] == 5
    assert params_generic[1] is None

# ---------------------------------------------------------------------------
# buscar_producto_por_alias
# ---------------------------------------------------------------------------

def test_buscar_producto_por_alias_prioriza_establecimiento_especifico(mock_db):
    mock_db.fetchone_result = ('ProductoX',)
    assert buscar_producto_por_alias('taco', id_establecimiento=10) == 'ProductoX'
    sql, params = mock_db.executed[0]
    assert 'where a.id_establecimiento = %s' in sql.lower()
    assert params[0] == 'taco'
    assert params[1] == 10

def test_buscar_producto_por_alias_fallback_generico(mock_db):
    # Simular que la primera consulta (específica) no devuelve nada
    # y la segunda (genérica) sí devuelve un producto.
    def side_effect(sql, params=None):
        mock_db.executed.append((sql, params))
        if 'id_establecimiento = %s' in sql.lower():
            mock_db.fetchone_result = None
        elif 'id_establecimiento IS NULL' in sql.lower():
            mock_db.fetchone_result = ('GenProducto',)
    mock_db.set_execute_side_effect(side_effect)
    result = buscar_producto_por_alias('sopa', id_establecimiento=3)
    assert result == 'GenProducto'
    # Deben haberse ejecutado dos consultas
    assert len(mock_db.executed) == 2
    first_sql, first_params = mock_db.executed[0]
    second_sql, second_params = mock_db.executed[1]
    assert 'id_establecimiento = %s' in first_sql.lower()
    assert 'id_establecimiento is null' in second_sql.lower()
    assert first_params[0] == 'sopa'
    assert second_params[0] == 'sopa'
