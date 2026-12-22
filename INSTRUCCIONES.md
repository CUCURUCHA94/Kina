# Guía de usuario de Kina

Kina es un bot de Telegram para registrar compras a partir de tickets o texto, organizar los productos y consultar los gastos. El bot responde a la cuenta de Telegram configurada para usarlo.

## Empezar

- `/start` inicia la conversación y muestra la ayuda.
- `/ayuda` vuelve a mostrar los comandos disponibles.
- `/menu` abre el menú interactivo.
- `/cancelar` cancela el flujo interactivo que esté en curso.

### Menú de Telegram

El menú principal ofrece:

- **Estadísticas**: gastos mensuales, por categoría o por establecimiento, y consulta de precios.
- **Verificación**: revisión de productos, alias y líneas sin medida.
- **Clasificar**: intenta asignar productos a las líneas aún no clasificadas.
- **Revisar tickets**: muestra los tickets que requieren revisión.
- **Ayuda**: muestra los comandos.
- **Registrar compra**: inicia el registro de una compra escrita.

En las pantallas del menú se puede volver con los botones **‹ Volver** o **‹ Menú**.

> **Espacio para captura:** menú principal de Telegram.

## Registrar compras

### Subir un ticket

Envía al bot una foto del ticket como imagen. Kina responde con un resumen del establecimiento, el importe y las líneas guardadas, e indica si alguna línea no tiene producto o medida, si hay diferencias en los importes o si el ticket requiere revisión.

Si el ticket no muestra una fecha correcta, añade al pie de foto una fecha en uno de estos formatos:

- `fecha AAAA-MM-DD`
- `fecha DD/MM/AAAA`

Por ejemplo: `fecha 2026-03-18`.

Si el ticket ya se había enviado, Kina avisa de que es un duplicado. Si no puede procesarlo en ese momento, conserva el envío y lo reintenta automáticamente cada cinco minutos. También se puede solicitar un reintento con `/reintentar`. Tras 12 intentos fallidos, avisa de que hay que volver a enviar la foto.

> **Espacio para captura:** envío de una foto y respuesta de resumen.

### Registrar una compra escrita

Escribe `/compra` seguido de los datos disponibles. También puedes pulsar **Registrar compra** en `/menu` y escribirlos cuando el bot lo pida.

Ejemplo:

```text
/compra leche en Tienda, 1,25 euros, 1 litro, hoy
```

Kina presenta una vista previa con producto, establecimiento, importe, cantidad, unidad y fecha. Usa los botones:

- **Guardar** para registrar la compra.
- **Editar** para elegir un campo y escribir su nuevo valor.
- **Cancelar** para descartar el borrador.
- **Vista previa** para volver al resumen después de editar.

## Consultar precios y gastos

- `/precio <producto>` consulta el precio de un producto. En el menú, entra en **Estadísticas → Precio de un producto** y escribe su nombre.
- `/gasto [meses]` muestra los gastos mensuales y un gráfico. Sin número, consulta los últimos 6 meses.
- `/categorias [meses]` muestra el gasto por categoría y un gráfico. Sin número, consulta desde el inicio del mes.
- `/establecimientos [meses]` muestra el gasto por establecimiento y un gráfico. Sin número, consulta desde el inicio del mes.

Desde **Estadísticas**, elige el informe y el periodo. Para los informes por categoría y establecimiento están disponibles **Este mes**, **3 meses**, **6 meses** y **Año**; para el gasto mensual, **3 meses**, **6 meses** y **Año**.

## Clasificar y revisar

### Clasificación de líneas

Pulsa **Clasificar** en el menú o envía `/clasificar`. Kina intenta relacionar las líneas de tickets con productos conocidos y presenta un resumen del resultado.

### Tickets por revisar

Pulsa **Revisar tickets** o envía `/revisar` para ver los tickets marcados para revisión. Cada ticket muestra el total guardado, la suma de sus líneas y la diferencia. Ábrelo para consultar el comercio, la fecha y el detalle; puedes corregir el total o el texto, la cantidad, la unidad y el importe pagado de una línea. Los cambios se muestran antes de guardarse: **Guardar** actualiza el mismo ticket y **Cancelar** descarta la vista previa. Si la diferencia supera 0,05 €, el ticket continúa en revisión.

### Alias, productos y líneas sin medida

Pulsa **Verificación** en el menú o envía `/pendientes`. Selecciona una de estas listas:

- **Alias**: nombres tal como aparecen en los tickets y el producto al que están asociados.
- **Productos**: productos pendientes de verificar.
- **Sin medida**: líneas de tickets cuya cantidad o unidad todavía no se ha indicado.

En las listas de alias y productos, pulsa el número de un elemento para abrir su ficha. Allí puedes marcarlo como **Correcto**, volver a la lista y, según el elemento, cambiar el producto asociado, renombrar el producto, editar su categoría o unidad y configurar el formato del alias. Para productos también se puede fusionar un producto con otro. Las pantallas de categorías permiten asignar, crear, renombrar o fusionar categorías. **Todos correctos** marca los elementos de la página como verificados.

Para asignar una medida a una línea, primero revisa el producto o texto del ticket, el importe pagado, qué cantidad se mide y para qué se usará. Indica una cantidad mayor que cero y elige una unidad compatible con el producto (`kg`/`g`, `l`/`ml` o `ud`). El importe pagado es distinto del precio calculado por unidad base (`€/kg`, `€/l` o `€/ud`). Si la línea aún no tiene producto vinculado, clasifícala antes de medirla. Si hay una medida anterior compatible, también puedes reutilizarla.

**Dejar para luego** conserva la línea en **Sin medida**. **No volver a pedir** solicita confirmación y solo descarta la medida de esa línea; no borra el ticket.

Al procesar un ticket, Kina puede preguntar directamente por las líneas que necesitan medida. También puedes retomarlas más tarde desde `/pendientes` → **Sin medida**.

> **Espacio para captura:** ficha de un producto o alias pendiente.
>
> **Espacio para captura:** pantalla para asignar una medida.

## Comandos disponibles

| Comando | Qué hace |
| --- | --- |
| `/start` | Inicia el bot y muestra la ayuda. |
| `/ayuda` | Muestra la ayuda. |
| `/menu` | Abre el menú interactivo. |
| `/compra <texto>` | Prepara una compra escrita para revisar y guardar. |
| `/precio <producto>` | Consulta el precio de un producto. |
| `/gasto [meses]` | Consulta el gasto mensual del periodo indicado. |
| `/categorias [meses]` | Consulta los gastos por categoría. |
| `/establecimientos [meses]` | Consulta los gastos por establecimiento. |
| `/clasificar` | Clasifica líneas pendientes. |
| `/revisar` | Lista tickets que requieren revisión. |
| `/pendientes` | Abre las listas de verificación y de líneas sin medida. |
| `/verificado alias <id>` | Marca un alias como verificado. |
| `/verificado producto <id>` | Marca un producto como verificado. |
| `/reintentar` | Solicita reintentar tickets pendientes de procesamiento. |
| `/cancelar` | Cancela el flujo interactivo actual. |
