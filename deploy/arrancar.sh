#!/bin/sh
# Arranque del backend en Render.
set -e

# Render entrega la base como postgres://… o postgresql://…; SQLAlchemy necesita el driver psycopg.
case "$DATABASE_URL" in
  postgres://*)   DATABASE_URL="postgresql+psycopg://${DATABASE_URL#postgres://}" ;;
  postgresql://*) DATABASE_URL="postgresql+psycopg://${DATABASE_URL#postgresql://}" ;;
esac
export DATABASE_URL

# Dirección pública del backend (enlaces del PDF). Render la da en RENDER_EXTERNAL_URL.
export PUBLIC_BASE_URL="${PUBLIC_BASE_URL:-$RENDER_EXTERNAL_URL}"

mkdir -p "$(dirname "${AI_USAGE_LOG:-/tmp/ai-usage/usage.jsonl}")"

alembic upgrade head
python -m app.seed
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
