#!/usr/bin/env bash
# No `set -e` on purpose: step() below records each failure and carries on.
set -u -o pipefail
LOG=/home/nick/fantasy-warehouse/refresh.log
cd /home/nick/fantasy-warehouse || exit 1
SLEEPER_SEASON=$(date +%Y)
export SLEEPER_SEASON
DATABASE_URL="postgresql://dingwall:$(python3 -c "import urllib.parse;print(urllib.parse.quote(open('/home/nick/docker-apps/secrets/postgres_central_password').read().strip(),safe=''))")@127.0.0.1:5432/dingwall_hub"
export DATABASE_URL
PSQL="docker exec -i postgres-central psql -U dingwall -d dingwall_hub"
logdb(){ $PSQL -c "insert into fantasy.etl_log(step,status,detail) values ('$1','$2','$3');" > /dev/null 2>&1; }
STATUS=OK
step(){ NAME=$1; shift; if "$@" >> "$LOG" 2>&1; then logdb "$NAME" OK ""; else logdb "$NAME" FAIL "see refresh.log"; STATUS=FAILED; fi }

echo "=== refresh started $(date) ===" >> "$LOG"
step ingest_sleeper      python3 ingest_sleeper.py
step ingest_external     python3 ingest_external.py
step ingest_picks        python3 ingest_picks.py
step ingest_fpros        python3 ingest_fantasypros.py
step ingest_transactions python3 ingest_transactions.py
step ingest_history      python3 ingest_history.py
step ingest_games        python3 ingest_games.py
step ingest_ffcoach      python3 ingest_ffcoach.py
step compute_signals     bash -c "$PSQL < compute_signals.sql"
COUNTS=$($PSQL -t -c "select 'stats='||(select count(*) from fantasy.fact_weekly_stats)||' values='||(select count(*) from fantasy.fact_trade_value)||' tx='||(select count(*) from fantasy.fact_transaction)" 2>/dev/null | xargs)
logdb refresh_summary "$STATUS" "$COUNTS"
echo "=== refresh $STATUS $(date) ===" >> "$LOG"
unset DATABASE_URL

NTFY=$(grep '^NTFY_URL=' /home/nick/docker-apps/scripts/secrets.conf | cut -d= -f2-)
test -n "$NTFY" && curl -s -m 10 -H "Title: Fantasy Warehouse" -d "Weekly refresh: $STATUS" "$NTFY" > /dev/null
KUMA=$(grep '^KUMA_FANTASY_PUSH=' /home/nick/docker-apps/scripts/secrets.conf | cut -d= -f2-)
if test -n "$KUMA"; then
  if test "$STATUS" = "OK"; then curl -s -m 10 "$KUMA?status=up&msg=refresh+OK" > /dev/null
  else curl -s -m 10 "$KUMA?status=down&msg=refresh+FAILED" > /dev/null; fi
fi
