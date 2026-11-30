#!/usr/bin/env bash
# Daily encrypted Postgres backup. Run from cron on the VPS (see docs/DEPLOY.md).
#
#   BACKUP_DIR            where to write (default /var/backups/logomind)
#   BACKUP_PASSPHRASE_FILE file holding the encryption passphrase (chmod 600,
#                          kept OFF this server too — a backup is useless if the
#                          key is lost with the disk)
#   RETENTION_DAYS        default 30; older archives are deleted
#
# Restore (database):
#   gpg --batch --passphrase-file KEY -d logomind-YYYY-MM-DD.sql.gz.gpg | gunzip \
#     | docker compose exec -T db psql -U logomind logomind
# Restore (recordings):
#   gpg --batch --passphrase-file KEY -d logomind-recordings-YYYY-MM-DD.tar.gz.gpg \
#     | docker compose exec -T web tar -C /data -xz
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/var/backups/logomind}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
PASSPHRASE_FILE="${BACKUP_PASSPHRASE_FILE:?BACKUP_PASSPHRASE_FILE must point to the passphrase file}"
cd "$(dirname "$0")/.."

umask 077
mkdir -p "$BACKUP_DIR"
out="$BACKUP_DIR/logomind-$(date +%F).sql.gz.gpg"
tmp="$out.partial"

docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
    | gzip -9 \
    | gpg --batch --yes --symmetric --cipher-algo AES256 --passphrase-file "$PASSPHRASE_FILE" -o "$tmp"
mv "$tmp" "$out"

# B9: voice recordings live in a docker volume, not in Postgres. Same
# encryption, same retention — a child's voice must never sit in a backup
# unencrypted.
rec="$BACKUP_DIR/logomind-recordings-$(date +%F).tar.gz.gpg"
docker compose exec -T web tar -C /data -cz recordings \
    | gpg --batch --yes --symmetric --cipher-algo AES256 --passphrase-file "$PASSPHRASE_FILE" -o "$rec.partial"
mv "$rec.partial" "$rec"

# Retention: 30 days, then gone.
find "$BACKUP_DIR" \( -name 'logomind-*.sql.gz.gpg' -o -name 'logomind-recordings-*.tar.gz.gpg' \) \
    -type f -mtime +"$RETENTION_DAYS" -delete
echo "backup ok: $out $rec"
