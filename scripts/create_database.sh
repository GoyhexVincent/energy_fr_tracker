#!/usr/bin/env bash
# Crée la base dédiée du Energy FR Tracker si elle n'existe pas.
#
# Production :
#   sudo -u postgres bash scripts/create_database.sh energy_db
# Développement, si le rôle possède CREATEDB :
#   bash scripts/create_database.sh energy_db "$USER"
set -euo pipefail

DB_NAME="${1:-energy_db}"
DB_OWNER="${2:-postgres}"
ADMIN_USER="${PGUSER_ADMIN:-postgres}"

if ! [[ "$DB_NAME" =~ ^[a-z_][a-z0-9_]*$ ]]; then
    echo "ERREUR : nom de base invalide : $DB_NAME" >&2
    exit 1
fi
if ! command -v psql >/dev/null 2>&1 || ! command -v createdb >/dev/null 2>&1; then
    echo "ERREUR : psql/createdb introuvables. Installer postgresql-client." >&2
    exit 1
fi

exists="$(psql -U "$ADMIN_USER" -d postgres -tAc \
    "SELECT 1 FROM pg_database WHERE datname = '$DB_NAME'")"
if [[ "$exists" == "1" ]]; then
    echo "La base '$DB_NAME' existe déjà — rien à faire."
    exit 0
fi
createdb -U "$ADMIN_USER" -O "$DB_OWNER" "$DB_NAME"
echo "Base '$DB_NAME' créée (propriétaire : $DB_OWNER)."
