"""Prompt para extraer los filtros de una consulta de precios."""

PROMPT_CONSULTA: str = """
Interpreta el texto como una consulta de precios y devuelve SOLO un objeto
JSON válido, sin markdown ni texto adicional:
{
  "producto": string | null,
  "establecimiento": string | null
}

Reglas:
- producto contiene únicamente el producto que la persona quiere consultar.
- establecimiento contiene el establecimiento solo si se menciona; en caso
  contrario devuelve null.
- No inventes ni completes información. Si no puedes identificar el producto,
  devuelve null.
"""
