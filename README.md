# Kina

Bot de Telegram para guardar tickets y consultar gastos.

## Requisitos

- Python 3.12 o Docker con Docker Compose.
- PostgreSQL accesible desde la aplicación.
- Un token de bot de Telegram, el ID de Telegram autorizado y una clave de Groq. La clave de Gemini es opcional.
- Para Docker Compose, la red Docker externa `postgres_dbnet` debe existir y permitir el acceso a PostgreSQL.

## Configuración

1. Copia `.env.example` como `.env`.
2. Sustituye los valores de ejemplo por los datos reales: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_USER_ID`, `GROQ_API_KEY` y los datos de conexión `DB_*`. `DB_HOST` debe ser accesible desde donde ejecutes Kina.
3. No compartas ni subas el `.env` al repositorio.

Para ejecutar Kina directamente con Python, instala las dependencias:

```powershell
python -m pip install -r requirements.txt
```

## Aplicar el esquema de base de datos

Con el entorno configurado, desde la raíz del proyecto ejecuta:

```powershell
python -m src.database.aplicar_schema
```

## Iniciar con Docker Compose

```powershell
docker compose up -d --build
```

Para seguir los logs:

```powershell
docker compose logs -f kina
```
