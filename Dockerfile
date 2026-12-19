# Kina - Bot Telegram para control de gastos
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg

WORKDIR /app

# Dependencias primero (mejor cache de capas)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Codigo
COPY config/ ./config/
COPY src/ ./src/
COPY datos/ ./datos/

# Inicializa una base vacía y arranca el bot solo si la preparación termina bien.
CMD ["sh", "-c", "python -m src.database.aplicar_schema --si-vacia && exec python -m src.main"]