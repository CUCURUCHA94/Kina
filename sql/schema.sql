--| #--#--# ESQUEMAS #--#--# |--
CREATE SCHEMA IF NOT EXISTS logs;
CREATE SCHEMA IF NOT EXISTS kina;

--| #--#--# LOGS #--#--# |--
CREATE TABLE IF NOT EXISTS logs.logs (
    id_log BIGSERIAL PRIMARY KEY,
    fecha_creacion TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    nivel VARCHAR(20) NOT NULL,
    modulo VARCHAR(100) NOT NULL,
    mensaje TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_logs_fecha ON logs.logs (fecha_creacion);
CREATE INDEX IF NOT EXISTS idx_logs_nivel ON logs.logs (nivel);


--| #--#--# CATEGORIAS #--#--# |--
CREATE TABLE IF NOT EXISTS kina.Categorias (
    id_categoria SERIAL PRIMARY KEY,
    nombre VARCHAR(100) UNIQUE NOT NULL
);

--| #--#--# ESTABLECIMIENTOS #--#--# |--
CREATE TABLE IF NOT EXISTS kina.Establecimientos (
    id_establecimiento SERIAL PRIMARY KEY,
    nombre VARCHAR(150) UNIQUE NOT NULL,
    tipo VARCHAR(50)
);

--| #--#--# PRODUCTOS GENERICOS #--#--# |--
CREATE TABLE IF NOT EXISTS kina.Productos (
    id_producto SERIAL PRIMARY KEY,
    nombre_estandar VARCHAR(150) UNIQUE NOT NULL,
    id_categoria INT,
    verificado BOOLEAN NOT NULL DEFAULT FALSE, --FALSE = creado por la IA, pendiente de revisar
    unidad_base VARCHAR(10) CHECK (unidad_base IN ('kg', 'l', 'ud')) NOT NULL,
    FOREIGN KEY (id_categoria) REFERENCES kina.Categorias(id_categoria) ON DELETE SET NULL
);

--| #--#--# ALIAS PRODUCTOS (DICCIONARIO) #--#--# |--
CREATE TABLE IF NOT EXISTS kina.Alias_Productos (
    id_alias SERIAL PRIMARY KEY,
    id_producto INT NOT NULL,
    id_establecimiento INT, --NULL = vale para cualquier establecimiento
    alias VARCHAR(255) NOT NULL,
    origen VARCHAR(10) NOT NULL DEFAULT 'ia',
    confianza NUMERIC(3, 2),
    verificado BOOLEAN NOT NULL DEFAULT FALSE,
    fecha_creacion TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    fecha_verificacion TIMESTAMP WITH TIME ZONE,
    FOREIGN KEY (id_producto) REFERENCES kina.Productos(id_producto) ON DELETE CASCADE,
    FOREIGN KEY (id_establecimiento) REFERENCES kina.Establecimientos(id_establecimiento) ON DELETE CASCADE,
    CHECK (origen IN ('ia', 'manual')),
    CHECK (confianza BETWEEN 0 AND 1),
    UNIQUE NULLS DISTINCT (id_establecimiento, alias)
);
CREATE INDEX IF NOT EXISTS alias_pendientes ON kina.Alias_Productos (verificado) WHERE verificado = FALSE;

--| #--#--# TRANSACCIONES #--#--# |--
CREATE TABLE IF NOT EXISTS kina.Transacciones (
    id_transaccion SERIAL PRIMARY KEY,
    fecha_hora TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    id_establecimiento INT,
    id_categoria INT, --NULL si es supermercado (el detalle va en Lineas_Ticket)
    importe_total NUMERIC(12, 2) NOT NULL,
    estado VARCHAR(10) NOT NULL DEFAULT 'ok' CHECK (estado IN ('ok', 'revisar')),
    tiene_ticket BOOLEAN NOT NULL DEFAULT FALSE,
    hash_ticket VARCHAR(64), --para detectar el mismo ticket subido dos veces
    origen VARCHAR(10) NOT NULL DEFAULT 'ticket' CHECK (origen IN ('ticket', 'manual')),
    FOREIGN KEY (id_establecimiento) REFERENCES kina.Establecimientos(id_establecimiento) ON DELETE RESTRICT,
    FOREIGN KEY (id_categoria) REFERENCES kina.Categorias(id_categoria) ON DELETE SET NULL,
    CHECK (importe_total >= 0)
);
CREATE UNIQUE INDEX IF NOT EXISTS ticket_duplicado ON kina.Transacciones (hash_ticket) WHERE hash_ticket IS NOT NULL;

--| #--#--# LINEAS TICKET #--#--# |--
CREATE TABLE IF NOT EXISTS kina.Lineas_Ticket (
    id_linea SERIAL PRIMARY KEY,
    id_transaccion INT NOT NULL,
    id_producto INT, --NULL = línea aún sin asignar
    id_alias INT, --qué alias hizo el match (para auditar)
    nombre_original_ticket VARCHAR(255) NOT NULL,
    cantidad NUMERIC(10, 3) NOT NULL,
    unidad_medida VARCHAR(20),
    precio_unitario_medida NUMERIC(10, 2),
    importe_linea NUMERIC(10, 2) NOT NULL,
    CHECK (unidad_medida IN ('kg', 'g', 'l', 'ml', 'ud')),
    FOREIGN KEY (id_transaccion) REFERENCES kina.Transacciones(id_transaccion) ON DELETE CASCADE,
    FOREIGN KEY (id_producto) REFERENCES kina.Productos(id_producto) ON DELETE RESTRICT,
    FOREIGN KEY (id_alias) REFERENCES kina.Alias_Productos(id_alias) ON DELETE SET NULL,
    CHECK (importe_linea >= 0),
    CHECK (cantidad > 0)
);

--| #--#--# VISTAS #--#--# |--
CREATE OR REPLACE VIEW kina.v_ultimo_precio AS
SELECT DISTINCT ON (l.id_producto, t.id_establecimiento)
    l.id_producto, t.id_establecimiento, l.precio_unitario_medida, l.unidad_medida, t.fecha_hora
FROM kina.Lineas_Ticket l
JOIN kina.Transacciones t ON t.id_transaccion = l.id_transaccion
WHERE l.id_producto IS NOT NULL AND l.precio_unitario_medida IS NOT NULL
ORDER BY l.id_producto, t.id_establecimiento, t.fecha_hora DESC;

--| #--#--# EXTENSIONES PARA BUSCAR SIMILITUD + INDICES#--#--# |--
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX IF NOT EXISTS alias_texto_trgm ON kina.Alias_Productos USING gin (alias gin_trgm_ops);
CREATE INDEX IF NOT EXISTS lineas_transaccion ON kina.Lineas_Ticket (id_transaccion);
CREATE INDEX IF NOT EXISTS lineas_producto ON kina.Lineas_Ticket (id_producto);
CREATE INDEX IF NOT EXISTS transacciones_fecha ON kina.Transacciones (fecha_hora);
CREATE INDEX IF NOT EXISTS transacciones_establecimiento ON kina.Transacciones (id_establecimiento);
CREATE UNIQUE INDEX IF NOT EXISTS productos_nombre_unico ON kina.Productos (lower(nombre_estandar));
CREATE UNIQUE INDEX IF NOT EXISTS categorias_nombre_unico ON kina.Categorias (lower(nombre));