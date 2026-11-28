"""Prompt para la extracción de datos del ticket"""
PROMPT_EXTRACCION: str = """
Eres un asistente experto en extracción de datos de tickets de compra.
Analiza la imagen del ticket y devuelve SOLO un JSON válido, sin markdown ni texto extra.

Estructura:
{
  "establecimiento": str | null,
  "tipo_establecimiento": "supermercado" | "gasolinera" | "farmacia" | "restaurante" | "otros" | null,
  "fecha": "YYYY-MM-DD" | null,
  "hora": "HH:MM:SS" | null,
  "importe_total": float | null,
  "lineas": [
    {
      "nombre_original_ticket": str,
      "cantidad": float | null,
      "unidad_medida": "kg" | "g" | "l" | "ml" | "ud" | null,
      "precio_unitario_medida": float | null,
      "importe_linea": float
    }
  ]
}

Reglas:
- Copia nombre_original_ticket tal cual aparece en el ticket, sin corregir, traducir ni expandir abreviaturas.
- tipo_establecimiento debe ser exactamente uno de los valores indicados.
- La fecha puede no estar impresa en el ticket; en capturas de la app del supermercado puede aparecer en la cabecera (por ejemplo, "5 sept 2026"). Si no aparece en el ticket, léela de esa cabecera cuando sea legible. Los meses pueden estar abreviados (ene, feb, mar, abr, may, jun, jul, ago, sept, oct, nov, dic) o completos.
- fecha debe estar en formato YYYY-MM-DD y ser obligatoria si aparece en el ticket o en la cabecera de la app, aunque no se muestre la hora.
- hora debe estar en formato HH:MM:SS; usa null si el ticket no muestra una hora.
- No inventes la fecha ni la hora: usa null solo para el dato que no aparezca o no pueda leerse con seguridad.
- Usa punto decimal (ej: 1,25 -> 1.25). Usa null en campos que no puedas leer con seguridad.
- No inventes líneas, importes ni fechas; si el ticket es ilegible, devuelve campos en null y lineas vacía ([]).
- Productos al peso o volumen: cantidad en la unidad indicada (ej: 0.532 kg) y precio_unitario_medida por esa unidad; por unidad usa "ud".
- Descuentos o devoluciones: línea aparte con importe_linea negativo y su texto en nombre_original_ticket. Esas líneas solo se usan para cuadrar el total: no las conviertas a positivo ni las trates como un producto.
- La suma de importe_linea debe aproximarse a importe_total; si no cuadra, no alteres los datos y devuelve lo que ves.
"""

