#!/usr/bin/env bash
set -u -o pipefail
B=/data/backups/postgres-central
mkdir -p "$B"
F="$B/dingwall_hub_$(date +%F).dump"
if docker exec postgres-central pg_dump -U dingwall -d dingwall_hub -Fc > "$F" 2>> /home/nick/fantasy-warehouse/backup.log; then
  find "$B" -name '*.dump' -mtime +14 -delete
  docker exec -i postgres-central psql -U dingwall -d dingwall_hub -c "insert into fantasy.etl_log(step,status,detail) values ('pg_dump','OK','$(du -h "$F" | cut -f1)');" > /dev/null 2>&1
else
  echo "backup FAILED $(date)" >> /home/nick/fantasy-warehouse/backup.log
fi
