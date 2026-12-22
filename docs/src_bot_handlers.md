# __init__.py
Marca el paquete que agrupa los manejadores del bot por responsabilidad.


# common.py
Reúne utilidades compartidas de los flujos: acceso a `user_data`, edición segura de mensajes, caducidad de estados y descarga de archivos de Telegram.

`_editar_mensaje_seguro`: Edita un mensaje y trata el caso en que el contenido ya era idéntico.

`_estado_caducado`: Comprueba si un estado interactivo ha expirado.

`_crear_descargador`: Adapta la descarga asíncrona de Telegram a los servicios síncronos.


# compra.py
Gestiona los comandos de compra y las interacciones para revisar borradores, configurar formatos y registrar medidas de líneas.

`_preguntar_medidas`: Inicia la captura de las medidas de un ticket.

`_manejar_callback_medida`: Procesa las opciones de medida, unidad, paginación y cancelación.

`_manejar_callback_sin_medida`: Gestiona las medidas pendientes, su aplazamiento y su descarte confirmado.

`_mostrar_borrador_compra`: Muestra la vista previa de una compra manual con opciones para guardar, editar o cancelar.

`cmd_compra`: Inicia el registro de una compra escrita.


# estadisticas.py
Atiende los comandos de gasto mensual, gasto por categoría y gasto por establecimiento, y prepara sus informes y gráficos.

`cmd_gasto`: Consulta y muestra el informe mensual.

`cmd_categorias`: Consulta y muestra el gasto por categoría.

`cmd_establecimientos`: Consulta y muestra el gasto por establecimiento.


# pendientes_callbacks.py
Procesa los botones de alias, productos, categorías, medidas y compras. Comprueba los estados interactivos antes de aplicar sus acciones.

`_reasignar_alias_y_recalcular`: Reasigna el alias y actualiza las líneas asociadas.

`manejar_callback_pendientes`: Enruta los botones de verificación, búsqueda y edición de pendientes.


# pendientes_listas.py
Construye las listas y tarjetas de alias, productos y líneas sin medida, junto con sus controles de paginación y verificación.

`_mostrar_lista_sin_medida`: Muestra las líneas pendientes y mantiene la página vigente cuando una se resuelve.

`_mostrar_tarjeta_sin_medida`: Muestra el detalle y las acciones disponibles para una línea.

`_mostrar_detalle_pendiente`: Presenta la ficha de un alias o producto.

`cmd_pendientes`: Adaptador legado no registrado; la verificación se inicia desde el menú.


# pendientes_texto.py
Recibe texto de los flujos interactivos, incluida la búsqueda de productos existentes y la edición de campos.

`manejar_texto_producto`: Valida y procesa el texto de los flujos de compra, medida y revisión.


# precios.py
Atiende la consulta de precios desde el comando correspondiente.

`cmd_precio`: Valida el acceso y presenta la respuesta de consulta de precios.


# tickets.py
Recibe fotos, presenta tickets que requieren revisión, gestiona sus correcciones y reintenta los tickets pendientes de procesamiento.

`mostrar_tickets_revisar`: Presenta la lista interactiva de tickets por revisar.

`manejar_callback_revision_ticket`: Abre el detalle y gestiona la vista previa, guardado y cancelación de correcciones.

`manejar_texto_revision_ticket`: Valida los campos escritos durante la edición de un ticket.

`manejar_foto`: Guarda y procesa una foto recibida.

`cmd_revisar`: Adaptador legado no registrado; la revisión se inicia desde **Menú → Tickets → Revisar tickets**.
