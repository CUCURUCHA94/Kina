# Kina

Bot de Telegram para guardar tickets y consultar gastos.

## Requisitos

- Python 3.12 o Docker con Docker Compose.
- PostgreSQL accesible desde la aplicación.
- Un token de bot de Telegram, el ID de Telegram autorizado y una clave de Groq. Gemini (`GEMINI_API_KEY`) es necesario para leer fotos.
- Para Docker Compose, la red Docker externa `postgres_dbnet` debe existir y permitir el acceso a PostgreSQL.

## Configuración

1. Copia `.env.example` como `.env`.
2. Sustituye los valores de ejemplo por los datos reales: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_USER_ID`, `GROQ_API_KEY` y los datos de conexión `DB_*`. `DB_HOST` debe ser accesible desde donde ejecutes Kina.
3. No compartas ni subas el `.env` al repositorio.

Para ejecutar Kina directamente con Python, instala las dependencias:

```powershell
python -m pip install -r requirements.txt
```

## Preparar el esquema y el diccionario

Con PostgreSQL y la base de datos ya creados y el entorno configurado, desde la raíz del proyecto ejecuta:

```powershell
python -m src.database.aplicar_schema
```

El comando aplica `datos/schema.sql` y carga `datos/diccionario_alias.csv` si existe. Si el CSV no está, el esquema queda preparado sin semilla. Para aplicar solo el esquema:

```powershell
python -m src.database.aplicar_schema --sin-diccionario
```

### Mantener la semilla del diccionario de alias

Para generar una propuesta desde la base de datos configurada en `.env`, ejecuta
desde la raíz:

```powershell
python -m src.database.exportar_diccionario
```

El exportador crea `datos/diccionario_alias.revisar.csv` con productos y alias
marcados como verificados. Revisa las asignaciones, unidades, formatos y
establecimientos antes de publicarlo. Si hay un mismo alias asignado a productos
distintos para el mismo establecimiento, el exportador avisa y no crea la
propuesta.

Cuando esté revisado, conserva una copia de la semilla anterior y sustituye
`datos/diccionario_alias.csv` por la propuesta aprobada. Ese CSV es la semilla
que se carga al inicializar una base vacía, incluido el primer arranque de
Docker Compose. No exporta compras, fechas, importes ni imágenes de tickets.

Para añadir la semilla a una base ya existente, con el entorno apuntando a esa
base, ejecuta:

```powershell
python -c "from src.database.importar_diccionario import importar_diccionario; print(importar_diccionario())"
```

La importación añade filas que faltan y deja intactos los conflictos con datos
locales; no reemplaza alias existentes. Haz una copia de seguridad antes de
cargar una semilla nueva y revisa el resumen de importación.

## Preparar e iniciar con Docker Compose

Antes del primer arranque, crea la base de datos de aplicación en PostgreSQL y configura explícitamente `DB_HOST` y `DB_NAME` en `.env`, junto con el usuario y la contraseña. Kina no crea bases de datos y el arranque automático rechaza `postgres`, `template0` y `template1`.

```powershell
docker compose up -d --build
```

El primer arranque inicializa una base completamente vacía con `datos/schema.sql` y carga `datos/diccionario_alias.csv` si existe. La inicialización se ejecuta en una transacción; si falla, se revierte y el bot no arranca. En los reinicios normales se comprueba que estén presentes los esquemas, tablas, vistas y columnas requeridos, y se omiten tanto el SQL como la semilla.

Si la comprobación encuentra un esquema parcial, incompatible o ajeno, el contenedor muestra el impedimento y se detiene sin modificar la base. No se realizan migraciones, reparaciones ni borrados automáticos. Detén el arranque, haz una copia de seguridad e inspecciona el catálogo; después restaura una base vacía conocida o resuelve el estado manualmente antes de volver a iniciar.

El CMD del contenedor puede sobrescribirse. Para ejecutar manualmente el preparador con el comportamiento actual:

```powershell
docker compose run --rm --build kina python -m src.database.aplicar_schema
```

Para seguir los logs:

```powershell
docker compose logs -f kina
```
