"""Prompt para extraer compras manuales de texto libre."""

PROMPT_MANUAL: str = """
Convierte el texto de una compra en SOLO un objeto JSON válido, sin markdown
ni texto adicional, con esta estructura:
{
  "producto": string | null,
  "establecimiento": string | null,
  "importe_total": number | null,
  "cantidad": number | null,
  "unidad": "kg" | "g" | "l" | "ml" | "ud" | null,
  "fecha": "YYYY-MM-DD" | null
}

Reglas:
- Extrae únicamente datos expresados en el texto. No inventes ni completes
  producto, establecimiento, importe, cantidad, unidad o fecha ausentes:
  devuelve null para cada dato que falte.
- Acepta importes decimales con coma y represéntalos como número JSON con
  punto decimal (por ejemplo, 3,50 -> 3.50).
- La unidad debe ser exactamente kg, g, l, ml o ud; usa null si no se indica.
- Para "hoy" y "ayer", calcula la fecha usando la fecha actual indicada en
  el mensaje del usuario. Devuelve siempre la fecha como YYYY-MM-DD.
- No deduzcas la cantidad o unidad a partir del producto.
"""
