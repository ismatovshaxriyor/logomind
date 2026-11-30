#!/usr/bin/env bash
# Wait for Postgres, optionally prepare the database, then run the command.
set -euo pipefail

DB_HOST="${POSTGRES_HOST:-db}"
DB_PORT="${POSTGRES_PORT:-5432}"

if [ -z "${DATABASE_URL:-}" ]; then
    echo "Waiting for PostgreSQL (${DB_HOST}:${DB_PORT})..."
    until nc -z "$DB_HOST" "$DB_PORT" 2>/dev/null; do
        sleep 1
    done
    echo "PostgreSQL is up."
fi

if [ "${RUN_MIGRATIONS:-false}" = "true" ]; then
    python manage.py migrate --noinput
    # Throttle counters live in the DB cache table (idempotent).
    python manage.py createcachetable
    python manage.py collectstatic --noinput
fi

exec "$@"
