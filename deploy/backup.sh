#!/usr/bin/env bash
# Nightly encrypted database backup. Installed by the deploy workflow as
# /etc/cron.d/connecttr-backup; run it by hand with: /opt/connecttr/backup.sh
#
#   mongodump -> gzip -> gpg (AES-256, BACKUP_PASSPHRASE) -> backups/ -> S3 (optional)
#
# Keeps BACKUP_KEEP_DAYS days (default 14) in both places. The result is written to
# `service_status` in the database, where the API's monitoring picks up a failure
# or a backup that stopped running. Restore with restore.sh.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=backup-lib.sh
. "$HERE/backup-lib.sh"
load_settings

STEP="starting"
report() {  # report "" on success, report "what failed" otherwise
  docker run --rm --network "$NETWORK" -e MONGO_URI -e MONGO_DB_NAME -e BACKUP_ERROR="$1" "$MONGO_IMAGE" \
    mongosh --quiet --nodb --eval '
      const conn = new Mongo(process.env.MONGO_URI);
      const err = process.env.BACKUP_ERROR || null;
      const set = err ? {error: err} : {error: null, at: new Date()};
      conn.getDB(process.env.MONGO_DB_NAME).service_status.updateOne({_id: "backup"}, {$set: set}, {upsert: true});
    ' >/dev/null || echo "Could not record the backup status" >&2
}
TMP=""
on_exit() {
  local code=$?
  [ -n "$TMP" ] && rm -f "$TMP"
  if [ $code -ne 0 ]; then
    echo "$(date -u +%FT%TZ) backup FAILED while $STEP" >&2
    report "failed while $STEP"
  fi
}
trap on_exit EXIT

if [ "${#BACKUP_PASSPHRASE}" -lt 20 ]; then
  STEP="checking BACKUP_PASSPHRASE (set at least 20 characters in backup.env)"
  exit 1
fi

umask 077
mkdir -p "$BACKUP_DIR"
exec 9>"$BACKUP_DIR/.lock"
flock -n 9 || { trap - EXIT; echo "Another backup is running"; exit 0; }

NAME="connecttr-$(date -u +%Y%m%dT%H%M%SZ).archive.gz.gpg"
TMP="$BACKUP_DIR/$NAME.partial"

STEP="dumping the database"
mongo_tool mongodump --db="$MONGO_DB_NAME" --archive --gzip --quiet \
  | gpg --batch --yes --quiet --pinentry-mode loopback --passphrase-fd 3 \
        --symmetric --cipher-algo AES256 --compress-algo none -o "$TMP" 3<<<"$BACKUP_PASSPHRASE"

STEP="checking the dump"
# reads it all back: catches a truncated file or a passphrase problem now, not on the day it's needed
gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 3 --decrypt "$TMP" 3<<<"$BACKUP_PASSPHRASE" | gzip -t
mv "$TMP" "$BACKUP_DIR/$NAME"
TMP=""

CUTOFF="connecttr-$(date -u -d "$BACKUP_KEEP_DAYS days ago" +%Y%m%dT%H%M%SZ)"
if [ -n "$BACKUP_S3_BUCKET" ]; then
  STEP="uploading to S3"
  s3 s3 cp "/backups/$NAME" "s3://$BACKUP_S3_BUCKET/connecttr/$NAME" --only-show-errors
  STEP="removing old backups from S3"
  s3 s3 ls "s3://$BACKUP_S3_BUCKET/connecttr/" </dev/null | awk '{print $4}' | { grep '^connecttr-' || true; } \
    | while read -r old; do
        if [[ "$old" < "$CUTOFF" ]]; then
          s3 s3 rm "s3://$BACKUP_S3_BUCKET/connecttr/$old" --only-show-errors </dev/null
        fi
      done
else
  echo "BACKUP_S3_BUCKET is not set: this backup exists only on this server" >&2
fi

STEP="removing old local backups"
for f in "$BACKUP_DIR"/connecttr-*.gpg; do
  if [[ "$(basename "$f")" < "$CUTOFF" ]]; then rm -f "$f"; fi
done

STEP="recording the result"
report ""
echo "$(date -u +%FT%TZ) backup done: $NAME ($(du -h "$BACKUP_DIR/$NAME" | cut -f1))"
