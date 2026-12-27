#!/bin/sh
set -eu

python -m app.config
alembic upgrade head
python -m app.db.seed
python -m app.auth.bootstrap
exec uvicorn app.main:app --host 0.0.0.0 --port 8000

