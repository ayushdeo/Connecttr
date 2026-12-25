#!/usr/bin/env bash
# Restore a backup made by backup.sh.
#
#   restore.sh --list                          what there is, here and in S3
#   restore.sh FILE                            into a separate database, <name>_restored,
#                                              so you can look before touching live data
#   restore.sh FILE --into-live                REPLACES the live database's collections
#
# FILE is a name from --list; it is fetched from S3 if it isn't on this server.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=backup-lib.sh
. "$HERE/backup-lib.sh"
load_settings

if [ "${1:-}" = "--list" ]; then
  echo "On this server:"; find "$BACKUP_DIR" -name '*.gpg' -printf '%f\n' 2>/dev/null | sort
  if [ -n "$BACKUP_S3_BUCKET" ]; then echo "In S3:"; s3 s3 ls "s3://$BACKUP_S3_BUCKET/connecttr/"; fi
  exit 0
fi
NAME="$(basename "${1:?usage: restore.sh --list | FILE [--into-live]}")"
FILE="$BACKUP_DIR/$NAME"
if [ ! -f "$FILE" ]; then
  [ -n "$BACKUP_S3_BUCKET" ] || { echo "$FILE not found" >&2; exit 1; }
  s3 s3 cp "s3://$BACKUP_S3_BUCKET/connecttr/$NAME" "/backups/$NAME" --only-show-errors
fi

TARGET="${MONGO_DB_NAME}_restored"
if [ "${2:-}" = "--into-live" ]; then
  TARGET="$MONGO_DB_NAME"
  if [ "${RESTORE_CONFIRM:-}" != "$MONGO_DB_NAME" ]; then
    echo "This replaces the live database. Stop the app first (docker compose stop api engine)."
    read -r -p "Type the database name ($MONGO_DB_NAME) to continue: " answer
    [ "$answer" = "$MONGO_DB_NAME" ] || { echo "Cancelled"; exit 1; }
  fi
fi

gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 3 --decrypt "$FILE" 3<<<"$BACKUP_PASSPHRASE" \
  | mongo_tool mongorestore --archive --gzip --drop --nsInclude="$MONGO_DB_NAME.*" \
      --nsFrom="$MONGO_DB_NAME.*" --nsTo="$TARGET.*"
echo "Restored $NAME into database $TARGET"
if [ "$TARGET" = "$MONGO_DB_NAME" ]; then
  echo "People and organizations deleted after this backup was made are back. Delete them again:"
  echo "see 'After a restore' in docs/13-aws-deployment.md."
fi
