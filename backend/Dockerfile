FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Librerías del sistema que WeasyPrint necesita para generar el PDF de cotización
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libharfbuzz-subset0 \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# requirements.txt (P2) siempre; requirements-ai.txt (P1) si existe;
# requirements-dev.txt solo cuando INSTALL_DEV=true (docker-compose local).
ARG INSTALL_DEV=false
COPY requirements*.txt ./
RUN pip install -r requirements.txt \
    && if [ -f requirements-ai.txt ]; then pip install -r requirements-ai.txt; fi \
    && if [ "$INSTALL_DEV" = "true" ]; then pip install -r requirements-dev.txt; fi

COPY . .

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
