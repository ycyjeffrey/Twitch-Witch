#!/usr/bin/env bash
# Unix/macOS/Linux helper for exporting & restoring Docker DB snapshots.
# Cross-platform equivalent (Windows PowerShell/CMD + Unix): python scripts/backup_db.py [export|restore]
set -euo pipefail

MODE="${1:-export}"
BACKUP_DIR="${BACKUP_DIR:-backups}"
PG_CONTAINER="${PG_CONTAINER:-twitch_witch_pg}"
MONGO_CONTAINER="${MONGO_CONTAINER:-twitch_witch_mongo}"
PG_USER="${POSTGRES_USER:-twitch}"
PG_DB="${POSTGRES_DB:-twitch_witch}"
MONGO_DB="${MONGO_DB:-twitch_witch}"

has_gzip_magic() {
  local magic
  magic="$(head -c 2 "$1" 2>/dev/null | od -An -tx1 | tr -d ' \n')"
  [[ "${magic}" == "1f8b" ]]
}

if [[ "${MODE}" == "export" ]]; then
  mkdir -p "${BACKUP_DIR}"
  PG_PART="${BACKUP_DIR}/postgres_backup.sql.part"
  MONGO_PART="${BACKUP_DIR}/mongo_backup.archive.gz.part"
  trap 'rm -f "${PG_PART}" "${MONGO_PART}"' EXIT

  echo "[1/2] Exporting PostgreSQL (${PG_DB}) -> ${BACKUP_DIR}/postgres_backup.sql ..."
  docker exec "${PG_CONTAINER}" pg_dump -U "${PG_USER}" -d "${PG_DB}" --clean --if-exists --encoding=UTF8 > "${PG_PART}"
  if [[ ! -s "${PG_PART}" ]]; then
    echo "Error: PostgreSQL export produced an empty output for '${PG_DB}'." >&2
    exit 1
  fi

  echo "[2/2] Exporting MongoDB (${MONGO_DB}) -> ${BACKUP_DIR}/mongo_backup.archive.gz ..."
  docker exec "${MONGO_CONTAINER}" mongodump --db="${MONGO_DB}" --archive --gzip > "${MONGO_PART}"
  if [[ ! -s "${MONGO_PART}" ]] || ! has_gzip_magic "${MONGO_PART}"; then
    echo "Error: MongoDB export did not produce a valid gzip archive for '${MONGO_DB}'." >&2
    exit 1
  fi

  mv -f "${PG_PART}" "${BACKUP_DIR}/postgres_backup.sql"
  mv -f "${MONGO_PART}" "${BACKUP_DIR}/mongo_backup.archive.gz"
  trap - EXIT
  echo "Done! Backups saved under ${BACKUP_DIR}/"
elif [[ "${MODE}" == "restore" ]]; then
  if [[ ! -s "${BACKUP_DIR}/postgres_backup.sql" || ! -s "${BACKUP_DIR}/mongo_backup.archive.gz" ]]; then
    echo "Error: Missing or empty backup files in ${BACKUP_DIR}/ (expected postgres_backup.sql and mongo_backup.archive.gz)." >&2
    exit 1
  fi
  if ! has_gzip_magic "${BACKUP_DIR}/mongo_backup.archive.gz"; then
    echo "Error: Invalid MongoDB backup archive (missing gzip header 0x1f8b): ${BACKUP_DIR}/mongo_backup.archive.gz" >&2
    exit 1
  fi

  echo "[1/2] Restoring PostgreSQL (${PG_DB}) from ${BACKUP_DIR}/postgres_backup.sql ..."
  docker exec -i "${PG_CONTAINER}" psql -v ON_ERROR_STOP=1 -U "${PG_USER}" -d "${PG_DB}" < "${BACKUP_DIR}/postgres_backup.sql"

  echo "[2/2] Restoring MongoDB (${MONGO_DB}) from ${BACKUP_DIR}/mongo_backup.archive.gz ..."
  docker exec -i "${MONGO_CONTAINER}" mongorestore --drop --archive --gzip < "${BACKUP_DIR}/mongo_backup.archive.gz"

  echo "Restore complete!"
else
  echo "Usage: bash scripts/backup_db.sh [export|restore]"
  exit 1
fi
