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
COPY scripts/ ./scripts/
COPY sql/ ./sql/

# Arranque: como modulo desde la raiz del proyecto.
CMD ["python", "-m", "src.main"]