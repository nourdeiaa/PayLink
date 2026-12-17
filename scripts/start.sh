#!/bin/sh
# Container entry point: migrate, seed the catalog, then serve. (Runs once per container.)
set -e
alembic upgrade head
python -m app.seed ${SEED_DEMO:+--demo}
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers "${WEB_CONCURRENCY:-4}"
