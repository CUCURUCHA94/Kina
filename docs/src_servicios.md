# analisis.py
Consulta y agrupa las transacciones para presentar gastos por mes, categoría y establecimiento.

`gasto_por_mes`: Devuelve los importes mensuales del periodo solicitado.

`gasto_por_categoria`: Agrupa los importes por categoría.

`gasto_por_establecimiento`: Agrupa los importes por comercio.


# compra_manual.py
Interpreta compras escritas, completa sus datos y guarda el borrador cuando el usuario lo confirma.

`interpretar_compra`: Extrae de un texto libre los campos de una compra.

`resolver_borrador`: Completa los datos reconocibles del borrador mediante los servicios existentes.

`actualizar_campo`: Valida y reemplaza un campo de un borrador.

`guardar_compra`: Guarda una compra manual y devuelve el identificador de su transacción.


# medidas.py
Convierte cantidades explícitas a unidades base del catálogo y calcula medidas desde los formatos de alias.

`convertir_a_base`: Convierte gramos a kilogramos y mililitros a litros, conservando las unidades compatibles.

`calcular_medida`: Calcula una medida solo cuando la unidad de la línea o un formato fijo permite hacerlo.


# normalizacion.py
Centraliza la normalización de texto para búsquedas y coincidencias del catálogo.

`normalizar_texto`: Pasa el texto a minúsculas, quita tildes y puntuación y colapsa los espacios.


# pendientes.py
Resuelve líneas aún sin producto y coordina la clasificación y reasignación de alias.

`resolver_linea`: Asigna a una línea un alias o producto existente y registra las coincidencias que correspondan.

`clasificar_pendientes`: Procesa las líneas pendientes y devuelve el resumen de asignaciones.

`reasignar_alias`: Cambia el producto de un alias y actualiza sus líneas.

`buscar_producto_revision`: Busca un producto por nombre exacto para evitar crear duplicados al editar.

`crear_producto_revision`: Crea un producto con la categoría y unidad elegidas.


# precios.py
Interpreta consultas de precio, resuelve el producto sin elegir coincidencias ambiguas y obtiene precios por unidad base.

`interpretar_consulta`: Extrae el producto y los filtros de una consulta escrita.

`resolver_producto`: Resuelve el producto cuando la coincidencia del catálogo es inequívoca.

`ranking_precio_por_base`: Devuelve compras ordenadas por precio en la unidad base.

`precio_mas_barato_por_base`: Selecciona el precio mínimo para el producto y unidad indicados.

`responder_consulta`: Formatea una respuesta de precio e indica las compras sin medida que no se incluyen.


# revision.py
Coordina las operaciones de lectura y actualización de alias, productos y categorías pendientes de verificación.

`listar_productos_similares`: Busca productos existentes por una parte de su nombre.

`obtener_detalle_pendiente`: Devuelve el detalle de un alias o producto.

`listar_pendientes_verificacion`: Combina y pagina alias y productos pendientes.

`marcar_verificado`: Marca como verificado el alias o producto seleccionado.


# tickets.py
Procesa los datos extraídos de tickets y ofrece las operaciones de lectura y corrección de los tickets en revisión.

`obtener_ticket_revision`: Devuelve los datos y líneas de un ticket que aún está en revisión.

`corregir_ticket_revision`: Valida las correcciones y las guarda conservando las medidas y precios derivados, la tolerancia de cuadre y la identificación original del ticket.

`procesar_ticket`: Comprueba duplicados, guarda una transacción y sus líneas, y marca la revisión cuando el total no cuadra.


# tickets_pendientes.py
Coordina el procesamiento y los reintentos de tickets pendientes, reutilizando una transacción ya creada cuando detecta un duplicado.

`procesar_pendiente`: Procesa una foto pendiente y actualiza su estado.

`reintentar_pendientes`: Reintenta los tickets elegibles y devuelve el resultado de cada uno.