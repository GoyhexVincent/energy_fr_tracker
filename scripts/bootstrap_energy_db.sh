#!/usr/bin/env bash
# Bootstrap idempotent de la base Energy FR Tracker.
#   bash scripts/bootstrap_energy_db.sh [energy_db]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SQL_FILE="$ROOT/sql/00_bootstrap.sql"
DB_NAME="${1:-energy_db}"

if ! [[ "$DB_NAME" =~ ^[a-z_][a-z0-9_]*$ ]]; then
    echo "ERREUR : nom de base invalide : $DB_NAME" >&2
    exit 1
fi
if [[ ! -f "$SQL_FILE" ]]; then
    echo "ERREUR : fichier introuvable : $SQL_FILE" >&2
    exit 1
fi
if ! command -v psql >/dev/null 2>&1; then
    echo "ERREUR : psql introuvable. Installer postgresql-client." >&2
    exit 1
fi
if ! sudo -u postgres psql -U postgres -d postgres -c "SELECT 1" >/dev/null 2>&1; then
    echo "ERREUR : impossible de se connecter en tant que postgres." >&2
    echo "Tester : sudo -u postgres psql -U postgres -d postgres -c 'SELECT current_user;'" >&2
    exit 1
fi

exists="$(sudo -u postgres psql -U postgres -d postgres -tAc \
    "SELECT 1 FROM pg_database WHERE datname = '$DB_NAME'")"
if [[ "$exists" != "1" ]]; then
    echo "Création de la base '$DB_NAME'…"
    sudo -u postgres psql -U postgres -d postgres \
        -c "CREATE DATABASE \"$DB_NAME\" OWNER postgres;"
else
    echo "La base '$DB_NAME' existe déjà."
fi

read -rsp "Mot de passe du rôle energy : " ENERGY_PASSWORD; echo
if [[ -z "$ENERGY_PASSWORD" ]]; then
    echo "ERREUR : mot de passe vide." >&2
    exit 1
fi
trap 'unset ENERGY_PASSWORD' EXIT

sudo -u postgres psql -U postgres -d postgres \
    -v energy_password="$ENERGY_PASSWORD" \
    -v dbname="$DB_NAME" \
    < "$SQL_FILE"

echo
echo "Bootstrap terminé."
echo "Vérification :"
sudo -u postgres psql -U postgres -d "$DB_NAME" -c \
    "SELECT nspname, pg_get_userbyid(nspowner) AS owner FROM pg_namespace WHERE nspname = 'energy';"
