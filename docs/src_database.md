# conexdb.py
Se encarga de realizar la conexión con la base de datos PostgreSQL mediante `psycopg2` usando los parámetros de `settings`, además de gestionar transacciones y ejecutar archivos SQL.

### Conexión y transacciones

`crear_conexion`: Abre y devuelve una conexión directa a PostgreSQL con un *timeout* configurable (5 segundos por defecto) y registra en `db.log` si ocurre algún error al conectar.

`gestionar_conexion`: Es un gestor de contexto que abre una conexión, la cede para ejecutar consultas y hace `commit` automático al salir sin fallos; si hay error, intenta hacer `rollback` y registra el fallo, cerrando siempre la conexión al final.

`verificar_conexion`: Ejecuta un `SELECT 1;` usando `gestionar_conexion` para comprobar si la base de datos responde y devuelve `True` o `False` sin propagar excepciones.

### Scripts e inicialización

`ejecutar_archivo_sql`: Lee un archivo `.sql` en UTF-8 desde la ruta indicada y ejecuta su contenido dentro de una conexión gestionada.

`init_db`: Inicializa el esquema y las tablas base ejecutando `schema.sql` desde el directorio configurado en `settings.DATOS_DIR`.


ㅤㅤ


# catalogo.py
Este módulo actúa como la capa de acceso a datos (DAL) para el catálogo de la base de datos bajo el esquema `kina` (categorías, productos y alias de tickets), encapsulando consultas SQL en Python y registrando errores con un logger propio.

### Helpers

`_obtener_cursor`: Es un gestor de contexto auxiliar que reutiliza un cursor de base de datos si ya se le pasa uno (útil para encadenar operaciones dentro de una misma transacción) o, en caso contrario, abre automáticamente una conexión y un cursor nuevos.


### Categorías

`crear_categoria`: Limpia y pasa a minúsculas el nombre de la categoría (lanzando error si queda vacío) e intenta insertarla ignorando duplicados por `lower(nombre)`. Devuelve una tupla `(id_categoria, creada)` donde el booleano indica si era nueva (`True`) o ya existía (`False`).

`renombrar_categoria`: Comprueba que la categoría exista y que el nuevo nombre normalizado no choque con otra categoría distinta; si todo está bien, actualiza el nombre y devuelve `'ok'`, o bien `'no_existe'` o `'duplicada'`.

`fusionar_categorias`: Verifica que el origen y el destino sean distintos y que ambos existan en la base de datos, reasigna todos los productos y transacciones de la categoría origen hacia la destino y finalmente borra la categoría origen.

`listar_categorias`: Consulta todas las filas de `kina.Categorias` ordenadas por `id_categoria` y las devuelve como una lista de diccionarios con sus columnas.


### Productos

`renombrar_producto`: Normaliza el nuevo nombre con `normalizar_texto`, comprueba que el producto exista y que no haya otro con ese mismo nombre ya registrado, y actualiza `nombre_estandar` devolviendo `'ok'`, `'no_existe'` o `'duplicado'`.

`insertar_producto`: Inserta un producto nuevo con su unidad base y categoría (si no existe por `nombre_estandar`), y devuelve su `id_producto`; si ya existía o venía sin nombre, recupera el id existente o devuelve `None` respectivamente.

`buscar_producto_por_nombre`: Busca un producto por coincidencia exacta de `nombre_estandar` y devuelve su `id_producto`, o `None` si no lo encuentra.

`listar_productos`: Obtiene todos los productos (`id_producto`, `nombre_estandar` y `unidad_base`) ordenados por identificador y los devuelve como una lista de diccionarios.

`listar_productos_similares`: Busca productos cuyo `nombre_estandar` contenga el texto indicado (sin distinguir mayúsculas ni minúsculas) y devuelve hasta `limite` resultados en forma de diccionarios.

`fusionar_productos`: Comprueba que ambos productos existan y sean distintos, mueve las líneas de ticket al producto destino, elimina los alias duplicados que ya tuviera el destino, reasigna el resto de alias, borra el producto origen y devuelve cuántas líneas y alias se movieron.

`listar_productos_pendientes`: Devuelve los productos que aún tienen `verificado = FALSE` (junto con el nombre de su categoría mediante `LEFT JOIN`), limitados por `limite` y ordenados por `id_producto`.

`actualizar_categoria_producto`: Cambia el `id_categoria` de un producto concreto y devuelve `True` si se modificó alguna fila o `False` si el producto no existía.

`actualizar_unidad_producto`:  Comprueba que `unidad_base` sea `'kg'`, `'l'` o `'ud'` y, si es válida, actualiza ese campo en el producto indicado devolviendo si hubo cambios.

`marcar_producto_verificado`: Marca `verificado = TRUE` en el producto correspondiente y devuelve `True` si se actualizó alguna fila.


### Alias

`insertar_alias`: Registra un alias asociado a un producto (y opcionalmente a un establecimiento, con confianza, verificación y origen) evitando duplicados; si ya existía, recupera y devuelve su `id_alias`.

`buscar_producto_por_alias`: Busca primero un alias exacto para el establecimiento indicado y, si no aparece, recurre a un alias genérico (`id_establecimiento IS NULL`), devolviendo `(id_producto, id_alias)` o `None`.

`listar_alias_pendientes`: Lista los alias no verificados (`verificado = FALSE`) junto con los nombres de su producto y establecimiento asociados, respetando el límite indicado.

`marcar_alias_verificado`: Actualiza un alias para poner `verificado = TRUE` y guardar la marca de tiempo actual en `fecha_verificacion`, devolviendo si afectó a alguna fila.

`guardar_formato_alias`: Valida que el modo sea `'fijo'` o `'variable'`, que la cantidad (si existe) sea positiva y que la unidad (si existe) esté permitida, y guarda esa configuración de formato en el alias.

`obtener_formato_alias`: Consulta y devuelve un diccionario con `formato_modo`, `formato_cantidad` y `formato_unidad` para el `id_alias` solicitado, o `None` si no existe.

`ultima_medida_alias`: Busca en `Lineas_Ticket` (unido con `Transacciones` para ordenar por fecha más reciente) la última medida no nula asociada al alias y devuelve su `cantidad_medida` y `unidad_base`.


ㅤㅤ


# Establecimientos.py
Módulo de acceso a datos para los establecimientos bajo el esquema `kina`, encargado de registrar y consultar comercios normalizando su nombre y registrando incidencias en `establecimientos.log`.

### Funciones

`insertar_establecimiento`: Normaliza el nombre a minúsculas sin espacios extremos, valida que tanto el nombre como el tipo existan e intenta insertarlo en `kina.establecimientos` ignorando conflictos por duplicado; si ya existía, recupera y devuelve su `id_establecimiento` (o `None` si faltan datos).

`buscar_establecimiento_por_nombre`: Normaliza el nombre de forma idéntica a la inserción, consulta `kina.establecimientos` por coincidencia exacta y devuelve su `id_establecimiento`, o `None` si está vacío o no existe.


ㅤㅤ


# tickets_pendientes.py
Módulo de acceso a datos para gestionar la cola de tickets pendientes de procesamiento en `kina.Tickets_Pendientes`, controlando su ciclo de vida (estados, reintentos y recuperación) y registrando errores en `tickets_pendientes.log`.

### Gestión de cola y estados

`crear_pendiente`: Inserta un nuevo ticket en estado `'pendiente'` con `intentos = 0` (guardando datos de Telegram y una fecha forzada opcional) y devuelve su `id_pendiente`.

`marcar_procesando`: Delega en `_actualizar_estado` para cambiar el estado del ticket a `'procesando'`.

`marcar_procesado`: Delega en `_actualizar_estado` para marcar el ticket como `'procesado'`, asociar `id_transaccion` y limpiar el campo `error`.

`marcar_error`: Delega en `_actualizar_estado` para pasar el ticket a `'error'`, registrar el mensaje recibido y sumar `1` a `intentos`.

`recuperar_procesando`: Devuelve a `'pendiente'` todos los tickets que se hubieran quedado en `'procesando'` (útil tras un reinicio o caída) y devuelve cuántas filas se actualizaron.

### Consultas y helpers

`listar_reintentables`: Devuelve como lista de diccionarios los tickets en `'pendiente'` o `'error'` que tengan menos de `max_intentos` (12 por defecto), ordenados por `id_pendiente`.

`obtener_pendiente`: Busca un ticket por `id_pendiente` y devuelve un diccionario con sus columnas, o `None` si no existe.

`_actualizar_estado`: Helper interno que ejecuta una consulta `UPDATE` parametrizada dentro de una conexión gestionada y lanza `ValueError` si el `id_pendiente` no afecta a ninguna fila.


ㅤㅤ


# Transacciones.py
Módulo de acceso a datos para transacciones y líneas de ticket bajo el esquema `kina`, encargado de comprobar duplicados, insertar registros, calcular y recalcular medidas/precios por unidad base y registrar errores en `transacciones.log`.

### Helpers y comprobaciones

`_obtener_cursor`: Gestor de contexto auxiliar que reutiliza un cursor si se le pasa uno (útil para encadenar operaciones dentro de una misma transacción) o, en caso contrario, abre una conexión y un cursor nuevos.

`existe_ticket`: Comprueba si ya existe una transacción en `kina.transacciones` con el `hash_ticket` indicado y devuelve `True` o `False`.

`obtener_id_transaccion_por_hash`: Devuelve el `id_transaccion` asociado a un `hash_ticket` (si no está vacío y existe), o `None` en caso contrario.

`existe_transaccion`: Comprueba si ya hay una transacción con el mismo `id_establecimiento`, `fecha_hora` (usando `NOW()` si es `None`) e `importe_total`, devolviendo un booleano.

### Inserción de transacciones y líneas

`insertar_transaccion`: Inserta un registro en `kina.transacciones` (usando `NOW()` si no se pasa `fecha_hora` y reutilizando el cursor si se indica) y devuelve su `id_transaccion`.

`insertar_linea`: Inserta una línea en `kina.lineas_ticket` consultando el formato del alias y la unidad base del producto para calcular, si coinciden, `cantidad_medida`, `unidad_base` y `precio_por_base`, devolviendo el `id_linea`.

### Medidas y recálculo

`aplicar_medida_linea`: Convierte la cantidad y unidad recibidas a unidad base, comprueba que coincidan con la del producto de la línea y actualiza `cantidad_medida`, `unidad_base`, `precio_por_base` y `medida_descartada = FALSE`, devolviendo si hubo cambios.

`listar_lineas_sin_medida`: Devuelve como lista de diccionarios las líneas de una transacción concreta que aún no tienen `precio_por_base` y no están descartadas, ordenadas por `id_linea`.

`listar_lineas_sin_medida_todas`: Lista líneas pendientes de medida de cualquier ticket (con datos de producto, establecimiento y fecha del ticket), paginadas con `offset` y `limite` y ordenadas de más recientes a más antiguas.

`obtener_linea_sin_medida`: Recupera una línea concreta pendiente de medida (y no descartada) junto con los datos de su ticket y producto, o `None` si no aplica.

`descartar_medida_linea`: Marca `medida_descartada = TRUE` en una línea que aún no tenga `precio_por_base` y devuelve `True` si se modificó alguna fila.

`recalcular_lineas_alias`: Recalcula `cantidad_medida`, `unidad_base` y `precio_por_base` para todas las líneas no descartadas asociadas a un `id_alias` según su formato actual y devuelve cuántas filas se actualizaron.

### Asignación y consultas

`asignar_producto_a_linea`: Actualiza `id_producto` e `id_alias` en una línea concreta (permitiendo reutilizar un cursor) y devuelve si se modificó alguna fila.

`obtener_transacciones`: Consulta transacciones en el rango `[fecha_desde, fecha_hasta)` —filtrando opcionalmente por `id_establecimiento`— ordenadas por fecha descendente y devueltas como lista de diccionarios.

`listar_transacciones_revisar`: Devuelve hasta `limite` transacciones con `estado = 'revisar'`, incluyendo el nombre del establecimiento mediante `LEFT JOIN`, ordenadas de más recientes a más antiguas.

`obtener_detalle_ticket_revision`: Devuelve los datos de un ticket aún en revisión y sus líneas guardadas.

`guardar_revision_ticket`: Bloquea el ticket y sus líneas, guarda las correcciones y actualiza en la misma transacción los precios derivados y el estado según la tolerancia recibida, sin modificar su hash.

`listar_lineas_pendientes`: Devuelve hasta `limite` líneas sin `id_producto` asignado junto con el `id_establecimiento` de su transacción, ordenadas por `id_linea`.

`asignar_producto_a_lineas`: Asigna en bloque `id_producto` e `id_alias` a todas las líneas indicadas en `ids_lineas` (si la lista no está vacía) y devuelve el número de filas modificadas.