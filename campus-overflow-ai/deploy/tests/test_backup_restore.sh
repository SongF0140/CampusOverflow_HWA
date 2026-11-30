#!/usr/bin/env sh
set -eu

test_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
deploy_dir=$(CDPATH= cd -- "$test_dir/.." && pwd)
scripts_dir="$deploy_dir/scripts"
real_gzip=$(command -v gzip)
work_dir=$(mktemp -d "${TMPDIR:-/tmp}/campus-overflow-backup-test.XXXXXX")
fake_bin="$work_dir/bin"
mkdir -p "$fake_bin"

cleanup() {
  rm -rf "$work_dir"
}
trap cleanup EXIT HUP INT TERM

cat > "$fake_bin/docker" <<'EOF'
#!/usr/bin/env sh
set -eu

printf '%s\n' "$*" >> "${FAKE_DOCKER_CALLS:?}"
case "$*" in
  *mysqldump*)
    if [ "${FAKE_DUMP_FAIL:-0}" = "1" ]; then
      printf 'partial mysqldump output\n'
      exit 1
    fi
    printf 'CREATE TABLE fixture (id int);\n-- Dump completed on 2026-11-30  0:00:00\n'
    ;;
  *"mysql -uroot"*)
    if [ "${FAKE_MYSQL_FAIL:-0}" = "1" ]; then
      cat >/dev/null
      exit 1
    fi
    cat > "${FAKE_RESTORE_CAPTURE:?}"
    ;;
  *)
    printf 'unexpected docker invocation: %s\n' "$*" >&2
    exit 99
    ;;
esac
EOF
chmod +x "$fake_bin/docker"

cat > "$fake_bin/gzip" <<'EOF'
#!/usr/bin/env sh
set -eu

mode=${FAKE_GZIP_MODE:-}
if [ "$mode" = "compression_fail" ] && [ "${1:-}" = "-c" ]; then
  exit 1
fi
if [ "$mode" = "invalid_archive" ] && [ "${1:-}" = "-c" ]; then
  printf 'not a gzip archive\n'
  exit 0
fi
if [ "$mode" = "invalid_archive" ] && [ "${1:-}" = "-t" ]; then
  exit 1
fi
exec "${REAL_GZIP:?}" "$@"
EOF
chmod +x "$fake_bin/gzip"

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

run_backup() {
  BACKUP_DIR="$work_dir/backups" \
  PATH="$fake_bin:$PATH" \
  REAL_GZIP="$real_gzip" \
  FAKE_DOCKER_CALLS="$work_dir/docker-calls" \
  FAKE_DUMP_FAIL="${FAKE_DUMP_FAIL:-0}" \
  FAKE_GZIP_MODE="${FAKE_GZIP_MODE:-}" \
  "$scripts_dir/backup.sh"
}

run_restore() {
  CONFIRM_RESTORE=YES \
  PATH="$fake_bin:$PATH" \
  REAL_GZIP="$real_gzip" \
  FAKE_DOCKER_CALLS="$work_dir/docker-calls" \
  FAKE_RESTORE_CAPTURE="$work_dir/restore-input.sql" \
  FAKE_MYSQL_FAIL="${FAKE_MYSQL_FAIL:-0}" \
  "$scripts_dir/restore.sh" "$1"
}

backup_files() {
  find "$work_dir/backups" -type f -name '*.sql.gz' -print 2>/dev/null || true
}

backup_temp_files() {
  find "$work_dir/backups" -type f -name '.campus-overflow-*' -print 2>/dev/null || true
}

# Successful backup: dump is written first, then a verified archive is published.
rm -rf "$work_dir/backups" "$work_dir/docker-calls" "$work_dir/restore-input.sql"
unset FAKE_DUMP_FAIL FAKE_GZIP_MODE
run_backup >/dev/null
backup_count=$(backup_files | wc -l | tr -d ' ')
[ "$backup_count" = "1" ] || fail "successful backup must create exactly one archive"
backup_file=$(backup_files)
gzip -t "$backup_file" || fail "successful backup archive must pass gzip validation"
gzip -dc "$backup_file" | grep -q 'CREATE TABLE fixture' \
  || fail "successful backup must contain the dump output"
[ -z "$(backup_temp_files)" ] || fail "successful backup must clean temporary files"

# A failed mysqldump must not be masked by a successful gzip process.
rm -rf "$work_dir/backups" "$work_dir/docker-calls"
export FAKE_DUMP_FAIL=1
if run_backup >/dev/null 2>&1; then
  fail "backup must fail when mysqldump fails"
fi
unset FAKE_DUMP_FAIL
[ -z "$(backup_files)" ] || fail "failed dump must not publish a backup archive"
[ -z "$(backup_temp_files)" ] || fail "failed dump must clean temporary files"

# Compression failure must not publish an archive.
rm -rf "$work_dir/backups" "$work_dir/docker-calls"
export FAKE_GZIP_MODE=compression_fail
if run_backup >/dev/null 2>&1; then
  fail "backup must fail when gzip fails"
fi
unset FAKE_GZIP_MODE
[ -z "$(backup_files)" ] || fail "compression failure must not publish a backup archive"
[ -z "$(backup_temp_files)" ] || fail "compression failure must clean temporary files"

# A non-gzip output that passes the producer must be rejected by integrity validation.
rm -rf "$work_dir/backups" "$work_dir/docker-calls"
export FAKE_GZIP_MODE=invalid_archive
if run_backup >/dev/null 2>&1; then
  fail "backup must fail when archive integrity validation fails"
fi
unset FAKE_GZIP_MODE
[ -z "$(backup_files)" ] || fail "invalid archive must not be published"
[ -z "$(backup_temp_files)" ] || fail "invalid archive must clean temporary files"

# Corrupt restore input must be rejected before MySQL is invoked.
rm -f "$work_dir/docker-calls" "$work_dir/restore-input.sql"
printf 'not a gzip archive\n' > "$work_dir/corrupt.sql.gz"
if run_restore "$work_dir/corrupt.sql.gz" >/dev/null 2>&1; then
  fail "restore must fail for a corrupt gzip archive"
fi
[ ! -e "$work_dir/docker-calls" ] || fail "restore must validate the archive before invoking Docker"
[ ! -e "$work_dir/restore-input.sql" ] || fail "corrupt archive must not reach MySQL"

# A MySQL import failure must return a non-zero status.
printf 'CREATE TABLE fixture (id int);\n' | gzip > "$work_dir/valid.sql.gz"
rm -f "$work_dir/docker-calls" "$work_dir/restore-input.sql"
export FAKE_MYSQL_FAIL=1
if run_restore "$work_dir/valid.sql.gz" >/dev/null 2>&1; then
  fail "restore must fail when mysql returns non-zero"
fi
unset FAKE_MYSQL_FAIL

# Successful restore passes the decompressed SQL through stdin, not a pipeline.
rm -f "$work_dir/docker-calls" "$work_dir/restore-input.sql"
run_restore "$work_dir/valid.sql.gz" >/dev/null
grep -q 'CREATE TABLE fixture' "$work_dir/restore-input.sql" \
  || fail "successful restore must import the complete decompressed SQL"

printf 'backup/restore failure tests passed\n'
