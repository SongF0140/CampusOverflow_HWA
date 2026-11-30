#!/usr/bin/env sh
set -eu

umask 077

deploy_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
compose_file="$deploy_dir/docker-compose.prod.yml"
backup_dir=${BACKUP_DIR:-"$deploy_dir/backups"}
timestamp=$(date +%Y%m%d-%H%M%S)
target="$backup_dir/campus-overflow-$timestamp.sql.gz"
dump_tmp=""
archive_tmp=""

cleanup() {
  [ -z "$dump_tmp" ] || rm -f "$dump_tmp"
  [ -z "$archive_tmp" ] || rm -f "$archive_tmp"
}
trap cleanup EXIT HUP INT TERM

mkdir -p "$backup_dir"
cd "$deploy_dir/.."

dump_tmp=$(mktemp "$backup_dir/.campus-overflow-dump.XXXXXX")
archive_tmp=$(mktemp "$backup_dir/.campus-overflow-archive.XXXXXX")

if ! docker compose --env-file "$deploy_dir/.env" -f "$compose_file" exec -T mysql \
  sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers campus_overflow' \
  > "$dump_tmp"; then
  echo "备份失败：mysqldump 未成功完成。" >&2
  exit 1
fi
if [ ! -s "$dump_tmp" ] || ! tail -n 1 "$dump_tmp" | grep -q 'Dump completed'; then
  echo "备份失败：转储文件为空或缺少完成标记。" >&2
  exit 1
fi
if ! gzip -c "$dump_tmp" > "$archive_tmp"; then
  echo "备份失败：gzip 压缩未成功完成。" >&2
  exit 1
fi
if [ ! -s "$archive_tmp" ] || ! gzip -t "$archive_tmp"; then
  echo "备份失败：压缩包完整性校验未通过。" >&2
  exit 1
fi

chmod 600 "$archive_tmp"
mv "$archive_tmp" "$target"
archive_tmp=""
rm -f "$dump_tmp"
dump_tmp=""
echo "备份完成：$target"
