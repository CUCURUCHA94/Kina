# __init__.py
Marca el paquete de la capa del bot.


# handler.py
Reexporta los comandos y manejadores de Telegram para que `main.py` los registre desde un único punto.


# menu.py
Reexporta los comandos, textos de ayuda y callbacks del menú interactivo.


# formateo.py
Contiene funciones de presentación para convertir resultados de servicios en mensajes de Telegram, sin acceder a la base de datos.

### Tickets, compras y pendientes

`resumen_ticket`: Resume una compra procesada, sus líneas pendientes y cualquier descuadre.

`lista_tickets_revisar`: Presenta el total guardado, la suma de líneas y la diferencia de cada ticket pendiente.

`formatear_borrador`: Muestra los datos de una compra manual antes de guardarla.

`lista_lineas_sin_medida`: Presenta las líneas que esperan una medida.

`texto_tarjeta_sin_medida`: Formatea los datos de una línea pendiente de medida.

`lista_pendientes_con_ids`: Formatea alias o productos pendientes e incluye sus identificadores.

### Informes

`texto_gasto_mensual`: Presenta los importes agrupados por mes.

`texto_gasto_por_categoria`: Presenta los importes agrupados por categoría.

`texto_gasto_por_establecimiento`: Presenta los importes agrupados por comercio.


# graficos.py
Genera en memoria los gráficos de gasto mensual, por categoría y por establecimiento para que los manejadores los envíen por Telegram.
