--| #--#--# CATEGORIAS #--#--# |--
CREATE TABLE kina.Categorias (
    id_categoria SERIAL PRIMARY KEY,
    nombre VARCHAR(100) UNIQUE NOT NULL
);

--| #--#--# ESTABLECIMIENTOS #--#--# |--
CREATE TABLE kina.Establecimientos (
    id_establecimiento SERIAL PRIMARY KEY,
    nombre VARCHAR(150) UNIQUE NOT NULL,
    tipo VARCHAR(50)
);

--| #--#--# PRODUCTOS GENERICOS #--#--# |--
CREATE TABLE kina.Productos (
    id_producto SERIAL PRIMARY KEY,
    nombre_estandar VARCHAR(150) UNIQUE NOT NULL,
    id_categoria INT,
    verificado BOOLEAN NOT NULL DEFAULT FALSE, --FALSE = creado por la IA, pendiente de revisar
    FOREIGN KEY (id_categoria) REFERENCES kina.Categorias(id_categoria) ON DELETE SET NULL
);

--| #--#--# ALIAS PRODUCTOS (DICCIONARIO) #--#--# |--
CREATE TABLE kina.Alias_Productos (
    id_alias SERIAL PRIMARY KEY,
    id_producto INT NOT NULL,
    id_establecimiento INT, --NULL = vale para cualquier establecimiento
    texto_normalizado VARCHAR(255) NOT NULL,
    origen VARCHAR(10) NOT NULL DEFAULT 'ia',
    confianza NUMERIC(3, 2),
    verificado BOOLEAN NOT NULL DEFAULT FALSE,
    fecha_creacion TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    fecha_verificacion TIMESTAMP WITH TIME ZONE,
    FOREIGN KEY (id_producto) REFERENCES kina.Productos(id_producto) ON DELETE CASCADE,
    FOREIGN KEY (id_establecimiento) REFERENCES kina.Establecimientos(id_establecimiento) ON DELETE CASCADE,
    CHECK (origen IN ('ia', 'manual')),
    UNIQUE NULLS NOT DISTINCT (id_establecimiento, texto_normalizado)
);
CREATE INDEX alias_pendientes ON kina.Alias_Productos (verificado) WHERE verificado = FALSE;

--| #--#--# TRANSACCIONES #--#--# |--
CREATE TABLE kina.Transacciones (
    id_transaccion SERIAL PRIMARY KEY,
    fecha_hora TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    id_establecimiento INT,
    id_categoria INT, --NULL si es supermercado (el detalle va en Lineas_Ticket)
    importe_total NUMERIC(12, 2) NOT NULL,
    tiene_ticket BOOLEAN NOT NULL DEFAULT FALSE,
    hash_ticket VARCHAR(64), --para detectar el mismo ticket subido dos veces
    FOREIGN KEY (id_establecimiento) REFERENCES kina.Establecimientos(id_establecimiento) ON DELETE RESTRICT,
    FOREIGN KEY (id_categoria) REFERENCES kina.Categorias(id_categoria) ON DELETE SET NULL,
    CHECK (importe_total >= 0)
);
CREATE UNIQUE INDEX ticket_duplicado ON kina.Transacciones (hash_ticket) WHERE hash_ticket IS NOT NULL;

--| #--#--# LINEAS TICKET #--#--# |--
CREATE TABLE kina.Lineas_Ticket (
    id_linea SERIAL PRIMARY KEY,
    id_transaccion INT NOT NULL,
    id_producto INT, --NULL = línea aún sin asignar
    id_alias INT, --qué alias hizo el match (para auditar)
    nombre_original_ticket VARCHAR(255) NOT NULL,
    cantidad NUMERIC(10, 3) NOT NULL,
    unidad_medida VARCHAR(20),
    precio_unitario_medida NUMERIC(10, 2),
    importe_linea NUMERIC(10, 2) NOT NULL,
    FOREIGN KEY (id_transaccion) REFERENCES kina.Transacciones(id_transaccion) ON DELETE CASCADE,
    FOREIGN KEY (id_producto) REFERENCES kina.Productos(id_producto) ON DELETE RESTRICT,
    FOREIGN KEY (id_alias) REFERENCES kina.Alias_Productos(id_alias) ON DELETE SET NULL,
    CHECK (importe_linea >= 0),
    CHECK (cantidad > 0)
);