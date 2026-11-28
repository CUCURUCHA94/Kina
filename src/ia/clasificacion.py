"""Módulo de clasificación de líneas mediante IA"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import json
import logging
from typing import Dict, List, Any, Optional
#--| Mis imports
from src.ia.cliente import llamar_groq
from src.ia.prompts.prompt_clasificacion import PROMPT_CLASIFICACION
from src.utils.logger import logger_personalizado
from src.database.catalogo import listar_productos

#----| Logger personalizado
logger: logging.Logger = logger_personalizado('IA-clasif', 'clasificacion.log')

## -- ## -- ## -- ## --| FUNCIONES |-- ## -- ## -- ## -- ##
#----| Clasificar líneas
def clasificar_lineas(
        lineas: List[Dict[str, Any]],
        categorias: List[str],
        productos_existentes: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Clasifica líneas de ticket en lotes de hasta 20 por llamada al modelo.

    Args:
        lineas: Lista de dicts con 'indice', 'nombre_original_ticket', 'unidad_medida'.
        categorias: Lista de nombres de categorías existentes.
        productos_existentes: Lista de dicts con nombre y unidad_base; si es None,
            se obtiene automáticamente desde listar_productos().
    Returns:
        Lista de dicts con 'indice', 'nombre_estandar', 'categoria', 'unidad_base'.
    Raises:
        ValueError: Si la respuesta JSON es inválida o no coincide el número de líneas.
    """
    if not lineas:
        return []

    #Paso 1: obtener productos existentes y preparar entrada para el prompt
    if productos_existentes is None:
        try:
            productos_raw: List[Dict[str, Any]] = listar_productos()
        except Exception as e:
            logger.warning(
                '[CLASIFICACION] --> no se pudieron listar productos (%s), usando lista vacía',e,)
            productos_raw = []
    else:
        productos_raw = productos_existentes

    lista_productos: List[Dict[str, Any]] = [
        {
            'nombre': prod.get('nombre') or prod.get('nombre_estandar', ''),
            'unidad_base': prod.get('unidad_base'),
        }
        for prod in productos_raw
        if isinstance(prod, dict)
    ]

    unidades_validas = {'kg', 'l', 'ud'}
    resultado: List[Dict[str, Any]] = []
    for inicio in range(0, len(lineas), 20):
        lote = lineas[inicio:inicio + 20]
        entrada: Dict[str, Any] = {
            'lineas': [
                {
                    'indice': linea.get('indice'),
                    'nombre_original_ticket': linea.get('nombre_original_ticket', ''),
                    'unidad_medida': linea.get('unidad_medida'),
                }
                for linea in lote
            ],
            'categorias': categorias,
            'productos_existentes': lista_productos,
        }

        mensajes: List[Dict[str, Any]] = [
            {'role': 'system', 'content': PROMPT_CLASIFICACION},
            {'role': 'user', 'content': json.dumps(entrada, ensure_ascii=False)},
        ]

        #Paso 2: llamar al modelo
        respuesta_raw: str = llamar_groq(mensajes, respuesta_json=True)

        #Paso 3: parsear y validar JSON
        try:
            respuesta: Dict[str, Any] = json.loads(respuesta_raw)
        except json.JSONDecodeError as e:
            logger.error('[CLASIFICACION] --> JSON inválido: %s', e)
            raise ValueError(f'Respuesta no es JSON válido: {e}') from e

        clasificaciones: List[Dict[str, Any]] = respuesta.get('clasificaciones', [])
        if not isinstance(clasificaciones, list):
            logger.error('[CLASIFICACION] --> "clasificaciones" no es lista')
            raise ValueError('Campo "clasificaciones" ausente o no es lista')

        #Paso 4: validar misma cantidad de líneas
        if len(clasificaciones) != len(lote):
            logger.error(
                '[CLASIFICACION] --> cuenta distinta: enviadas=%s recibidas=%s',
                len(lote), len(clasificaciones),
            )
            raise ValueError(
                f'Número de clasificaciones ({len(clasificaciones)}) '
                f'no coincide con líneas enviadas ({len(lote)})'
            )

        #Paso 5: validar cada clasificación y sanear unidad_base
        for i, cl in enumerate(clasificaciones):
            if not isinstance(cl, dict):
                raise ValueError(f'Clasificación {i} no es un objeto')
            indice = cl.get('indice')
            if indice != lote[i].get('indice'):
                raise ValueError(
                    f'Índice {i} no coincide: esperado {lote[i].get("indice")}, '
                    f'recibido {indice}')
            nombre_estandar = str(cl.get('nombre_estandar', '')).strip().lower()
            categoria = str(cl.get('categoria', '')).strip().lower()
            unidad_base = str(cl.get('unidad_base', '')).strip().lower()
            if unidad_base not in unidades_validas:
                logger.warning(
                    '[CLASIFICACION] --> unidad_base inválida "%s" en índice %s, usando "ud"',
                    unidad_base, indice,
                )
                unidad_base = 'ud'
            resultado.append({
                'indice': indice,
                'nombre_estandar': nombre_estandar,
                'categoria': categoria,
                'unidad_base': unidad_base,
            })

    logger.info('[CLASIFICACION] --> %s líneas clasificadas', len(resultado))
    return resultado
