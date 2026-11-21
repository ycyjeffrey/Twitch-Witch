#!/usr/bin/env bash
set -euo pipefail

MODE="${1:-export}"
BACKUP_DIR="backups"
PG_CONTAINER="${PG_CONTAINER:-twitch_witch_pg}"
MONGO_CONTAINER="${MONGO_CONTAINER:-twitch_witch_mongo}"
PG_USER="${POSTGRES_USER:-twitch}"
PG_DB="${POSTGRES_DB:-twitch_witch}"
MONGO_DB="${MONGO_DB:-twitch_witch}"

mkdir -p "${BACKUP_DIR}"

if [[ "${MODE}" == "export" ]]; then
  echo "[1/2] Exporting PostgreSQL (${PG_DB}) -> ${BACKUP_DIR}/postgres_backup.sql ..."
  docker exec "${PG_CONTAINER}" pg_dump -U "${PG_USER}" -d "${PG_DB}" --clean --if-exists > "${BACKUP_DIR}/postgres_backup.sql"

  echo "[2/2] Exporting MongoDB (${MONGO_DB}) -> ${BACKUP_DIR}/mongo_backup.archive.gz ..."
  docker exec "${MONGO_CONTAINER}" mongodump --db="${MONGO_DB}" --archive --gzip > "${BACKUP_DIR}/mongo_backup.archive.gz"

  echo "Done! Backups saved under ${BACKUP_DIR}/"
elif [[ "${MODE}" == "restore" ]]; then
  echo "[1/2] Restoring PostgreSQL (${PG_DB}) from ${BACKUP_DIR}/postgres_backup.sql ..."
  docker exec -i "${PG_CONTAINER}" psql -U "${PG_USER}" -d "${PG_DB}" < "${BACKUP_DIR}/postgres_backup.sql"

  echo "[2/2] Restoring MongoDB (${MONGO_DB}) from ${BACKUP_DIR}/mongo_backup.archive.gz ..."
  docker exec -i "${MONGO_CONTAINER}" mongorestore --drop --archive --gzip < "${BACKUP_DIR}/mongo_backup.archive.gz"

  echo "Restore complete!"
else
  echo "Usage: bash scripts/backup_db.sh [export|restore]"
  exit 1
fi
