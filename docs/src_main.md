# main.py
Punto de entrada de la aplicación: configura Telegram, registra comandos y manejadores, recupera tickets interrumpidos y arranca el sondeo de actualizaciones.

### Arranque y errores

`main`: Construye la aplicación con la configuración del proyecto, registra los comandos y flujos, recupera los tickets que quedaron procesándose y comienza el *polling*.

`post_init`: Publica en Telegram la lista de comandos disponibles.

`manejar_error`: Registra errores no controlados y avisa al usuario autorizado sin exponer información interna.
