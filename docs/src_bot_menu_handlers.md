# __init__.py
Marca el paquete que divide el menú de Telegram en módulos de acciones, estadísticas y entrada de texto.


# shared.py
Define el teclado principal, los botones de navegación y la edición segura de mensajes del menú.

`_teclado_principal`: Construye las opciones principales del menú.

`_teclado_volver_menu`: Añade navegación al menú a los teclados de sus submenús.


# acciones.py
Atiende `/menu` y enruta los botones de estadísticas, verificación, tickets y compra. La sección **Tickets** contiene la revisión y el reintento de pendientes.

`cmd_menu`: Muestra el menú principal al usuario autorizado.

`manejar_callback_menu`: Gestiona la navegación y ejecuta la acción elegida.


# estadisticas.py
Presenta los periodos disponibles y ejecuta los informes estadísticos del menú.

`_mostrar_periodos`: Muestra los periodos válidos para un informe.

`_ejecutar_informe`: Obtiene y presenta el informe seleccionado.


# texto.py
Gestiona las búsquedas de productos y las consultas iniciadas desde el menú.

`_iniciar_busqueda_producto`: Abre una búsqueda de catálogo o de precio con estado temporal.

`_mostrar_coincidencias`: Presenta productos existentes con nombre y unidad para elegirlos mediante botones.

`manejar_callback_busqueda`: Valida la selección del usuario y muestra el resultado asociado.

`manejar_texto_menu`: Procesa el texto introducido en una acción activa del menú.
