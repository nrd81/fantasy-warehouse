#!/usr/bin/env bash
set -u -o pipefail
cd /home/nick/fantasy-warehouse || exit 1
DATABASE_URL="postgresql://dingwall:$(python3 -c "import urllib.parse;print(urllib.parse.quote(open('/home/nick/docker-apps/secrets/postgres_central_password').read().strip(),safe=''))")@127.0.0.1:5432/dingwall_hub"
export DATABASE_URL
if VALUES_ONLY=1 python3 ingest_external.py && python3 ingest_picks.py >> /home/nick/fantasy-warehouse/snapshot.log 2>&1; then S=OK; else S=FAIL; fi
python3 /home/nick/fantasy-warehouse/ingest_fantasypros.py >> /home/nick/fantasy-warehouse/snapshot.log 2>&1 || S=FAIL
docker exec -i postgres-central psql -U dingwall -d dingwall_hub -c "insert into fantasy.etl_log(step,status,detail) values ('values_snapshot','$S','');" > /dev/null 2>&1
unset DATABASE_URL
