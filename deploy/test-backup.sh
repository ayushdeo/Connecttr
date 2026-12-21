#!/usr/bin/env bash
# CI: back up a real MongoDB, damage the data, restore it, compare. Needs Docker and gpg.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
export APP_DIR; APP_DIR="$(mktemp -d)"
export BACKUP_NETWORK="connecttr-backup-test"
cleanup() { docker rm -f backup-test-mongo >/dev/null 2>&1 || true; docker network rm "$BACKUP_NETWORK" >/dev/null 2>&1 || true; }
trap cleanup EXIT
cleanup
docker network create "$BACKUP_NETWORK" >/dev/null
docker run -d --name backup-test-mongo --network "$BACKUP_NETWORK" mongo:7 >/dev/null
sh_mongo() { docker exec backup-test-mongo mongosh --quiet "$1" --eval "$2"; }
for _ in $(seq 1 30); do sh_mongo test 'db.runCommand({ping:1}).ok' >/dev/null 2>&1 && break; sleep 1; done

cat > "$APP_DIR/.env" <<ENV
MONGO_URI=mongodb://backup-test-mongo:27017/?retryWrites=true&w=majority
MONGO_DB_NAME=shop_db
ENV
cat > "$APP_DIR/backup.env" <<ENV
BACKUP_PASSPHRASE=
BACKUP_KEEP_DAYS=14
ENV
status() { sh_mongo shop_db "const s=db.service_status.findOne({_id:'backup'}); print($1)"; }
expect() { [ "$2" = "$3" ] || { echo "FAIL: $1: expected '$3', got '$2'"; exit 1; }; echo "ok: $1"; }

sh_mongo shop_db 'db.leads.insertMany([{name:"Maya"},{name:"Raj"}]); db.leads.createIndex({name:1},{unique:true})' >/dev/null

"$HERE/backup.sh" && { echo "FAIL: ran without a passphrase"; exit 1; }
expect "a failure is recorded" "$(status '/BACKUP_PASSPHRASE/.test(s.error)')" "true"

sed -i 's/^BACKUP_PASSPHRASE=.*/BACKUP_PASSPHRASE="correct horse battery staple 42"/' "$APP_DIR/backup.env"
mkdir -p "$APP_DIR/backups"
touch "$APP_DIR/backups/connecttr-20200101T000000Z.archive.gz.gpg"
"$HERE/backup.sh"
expect "success is recorded" "$(status 's.error === null && Date.now() - s.at < 60000')" "true"
FILE="$(find "$APP_DIR/backups" -name '*.gpg' -printf '%f\n')"
expect "old backups are removed, one is left" "$(echo "$FILE" | wc -l)" "1"
expect "the file is encrypted" "$(gzip -t "$APP_DIR/backups/$FILE" 2>/dev/null && echo plain || echo encrypted)" "encrypted"

sh_mongo shop_db 'db.leads.deleteOne({name:"Maya"}); db.leads.insertOne({name:"Wrong"})' >/dev/null
"$HERE/restore.sh" "$FILE"
names='print(db.leads.find().sort({name:1}).toArray().map(d=>d.name).join())'
expect "a copy is restored next to the live data" "$(sh_mongo shop_db_restored "$names")" "Maya,Raj"
expect "live data wasn't touched" "$(sh_mongo shop_db "$names")" "Raj,Wrong"
RESTORE_CONFIRM=shop_db "$HERE/restore.sh" "$FILE" --into-live
expect "live data is restored" "$(sh_mongo shop_db "$names")" "Maya,Raj"
expect "indexes too" "$(sh_mongo shop_db 'print(db.leads.getIndexes().some(i=>i.unique))')" "true"
echo "Backup and restore work."
