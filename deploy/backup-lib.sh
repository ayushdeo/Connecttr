# Shared by backup.sh and restore.sh. Not run on its own.
APP_DIR="${APP_DIR:-/opt/connecttr}"
ENV_FILE="${ENV_FILE:-$APP_DIR/.env}"
BACKUP_ENV_FILE="${BACKUP_ENV_FILE:-$APP_DIR/backup.env}"
BACKUP_DIR="${BACKUP_DIR:-$APP_DIR/backups}"
MONGO_IMAGE="${BACKUP_MONGO_IMAGE:-mongo:7}"
AWS_IMAGE="${BACKUP_AWS_IMAGE:-amazon/aws-cli:latest}"

# setting NAME FILE: read one value without executing the file (a MongoDB URI contains &)
setting() {
  local v
  v="$(sed -n "s/^$1=//p" "$2" | tail -n 1 | tr -d '\r')"
  v="${v#\"}"; v="${v%\"}"; v="${v#\'}"; v="${v%\'}"
  printf '%s' "$v"
}

load_settings() {
  local f
  for f in "$ENV_FILE" "$BACKUP_ENV_FILE"; do
    [ -r "$f" ] || { echo "Can't read $f (see deploy/$(basename "$f" | sed 's/^\.env$/.env.prod/').example)" >&2; exit 1; }
  done
  MONGO_URI="$(setting MONGO_URI "$ENV_FILE")"
  MONGO_DB_NAME="$(setting MONGO_DB_NAME "$ENV_FILE")"
  BACKUP_PASSPHRASE="$(setting BACKUP_PASSPHRASE "$BACKUP_ENV_FILE")"
  BACKUP_KEEP_DAYS="$(setting BACKUP_KEEP_DAYS "$BACKUP_ENV_FILE")"; BACKUP_KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
  BACKUP_S3_BUCKET="$(setting BACKUP_S3_BUCKET "$BACKUP_ENV_FILE")"
  BACKUP_S3_ENDPOINT="$(setting BACKUP_S3_ENDPOINT "$BACKUP_ENV_FILE")"
  AWS_ACCESS_KEY_ID="$(setting BACKUP_S3_KEY_ID "$BACKUP_ENV_FILE")"
  AWS_SECRET_ACCESS_KEY="$(setting BACKUP_S3_SECRET "$BACKUP_ENV_FILE")"
  AWS_DEFAULT_REGION="$(setting BACKUP_S3_REGION "$BACKUP_ENV_FILE")"; AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
  # passed to containers by name (-e NAME), so values never show up in `ps`
  export MONGO_URI MONGO_DB_NAME AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_DEFAULT_REGION
  [ -n "$MONGO_URI" ] && [ -n "$MONGO_DB_NAME" ] || { echo "MONGO_URI and MONGO_DB_NAME must be set in $ENV_FILE" >&2; exit 1; }
  # with the optional local MongoDB the host name "mongo" only resolves on the compose network
  NETWORK="${BACKUP_NETWORK:-}"
  if [ -z "$NETWORK" ]; then
    if docker network inspect connecttr_default >/dev/null 2>&1; then NETWORK=connecttr_default; else NETWORK=bridge; fi
  fi
}

# mongo_tool mongodump|mongorestore ARGS... : the connection string goes in a config
# file inside the container, never on a command line
mongo_tool() {
  docker run --rm -i --network "$NETWORK" --memory 384m -e MONGO_URI "$MONGO_IMAGE" bash -c '
    umask 077
    printf "uri: '\''%s'\''\n" "$(printf %s "$MONGO_URI" | sed "s/'\''/'\'\''/g")" > /tmp/uri.yaml
    tool="$1"; shift
    exec "$tool" --config=/tmp/uri.yaml "$@"' _ "$@"
}

s3() {
  local endpoint=()
  [ -n "$BACKUP_S3_ENDPOINT" ] && endpoint=(--endpoint-url "$BACKUP_S3_ENDPOINT")
  docker run --rm -i --network "$NETWORK" -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_DEFAULT_REGION \
    -v "$BACKUP_DIR:/backups" "$AWS_IMAGE" "${endpoint[@]}" "$@"
}
