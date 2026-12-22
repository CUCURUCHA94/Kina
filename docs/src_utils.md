# __init__.py
Marca el paquete de utilidades compartidas.


# logger.py
Configura los loggers propios del proyecto, sus archivos de salida y el envío de eventos al registro de PostgreSQL.

### Registro

`logger_personalizado`: Crea o recupera un logger con los manejadores del proyecto y el archivo indicado.

`PostgresHandler`: Escribe registros en PostgreSQL y evita que un fallo de persistencia interrumpa el flujo principal.

`_cerrar_sistema_logs`: Cierra los manejadores registrados al finalizar el proceso.
