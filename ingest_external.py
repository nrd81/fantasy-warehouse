"""Phase 2: external feeds -> fantasy warehouse (postgres-central).
Run with: python3 ingest_external.py

1) nflverse 2025 weekly player stats -> fantasy.fact_weekly_stats
   (gsis ids mapped to Sleeper ids via the DynastyProcess crosswalk)
2) FantasyCalc trade values (dynasty + redraft) -> fantasy.fact_trade_value

Idempotent upserts - safe to re-run. Env: DATABASE_URL. Optional: STATS_SEASON (default 2025).
Sources: official/public data files and APIs only. No scraping.
"""
import csv, io, json, os, sys, urllib.request
import psycopg2
from psycopg2.extras import execute_values

SEASON = int(os.environ.get("STATS_SEASON", "2025"))
UA = {"User-Agent": "fantasy-warehouse/1.0 (personal project)"}

STATS_URLS = [
    f"https://github.com/nflverse/nflverse-data/releases/download/player_stats/player_stats_{SEASON}.csv",
    f"https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{SEASON}.csv",
    f"https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_reg_{SEASON}.csv",
]
XWALK_URL = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/db_playerids.csv"
FCALC_URL = "https://api.fantasycalc.com/values/current?isDynasty={d}&numQbs=1&numTeams=12&ppr=1"

DDL = """
create table if not exists fantasy.fact_trade_value (
  player_id     text,
  as_of         date default current_date,
  format        text,
  value         int,
  overall_rank  int,
  position_rank int,
  trend_30d     int,
  primary key (player_id, as_of, format)
);
"""


def fetch(url):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=120).read()


def fetch_stats():
    """Try known nflverse naming patterns; validate before trusting."""
    for u in STATS_URLS:
        try:
            data = fetch(u)
            head = data[:2000].decode("utf-8", "replace")
            if len(data) > 200_000 and "player_id" in head:
                print(f"stats source OK: {u} ({len(data)/1e6:.1f} MB)")
                return data
            print(f"skipped (too small / wrong shape): {u}")
        except Exception as e:
            print(f"skipped ({e}): {u}")
    sys.exit("FATAL: no working nflverse stats URL - report this, do not guess")


def pick(row, *names):
    for n in names:
        v = row.get(n)
        if v not in (None, "", "NA"):
            return v
    return None


def main():
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    cur = conn.cursor()
    cur.execute(DDL)

    # --- crosswalk: gsis -> sleeper
    xw = {}
    for row in csv.DictReader(io.StringIO(fetch(XWALK_URL).decode("utf-8", "replace"))):
        g, s = pick(row, "gsis_id"), pick(row, "sleeper_id")
        if g and s:
            xw[g.strip()] = s.strip()
    print(f"crosswalk: {len(xw)} gsis->sleeper mappings")

    # --- weekly stats (regular season only)
    rows, unmatched = {}, 0
    for r in csv.DictReader(io.StringIO(fetch_stats().decode("utf-8", "replace"))):
        st = pick(r, "season_type")
        if st is not None and st not in ("REG",):
            continue
        sid = xw.get((pick(r, "player_id") or "").strip())
        if sid is None:
            unmatched += 1
            continue
        wk = pick(r, "week")
        if wk is None:
            continue
        key = (sid, SEASON, int(wk))
        rows[key] = key + (
            None,  # snaps: separate nflverse dataset, later enhancement
            pick(r, "targets"),
            pick(r, "receiving_air_yards", "air_yards"),
            pick(r, "fantasy_points_ppr", "fantasy_points"),
        )
    execute_values(cur, """
        insert into fantasy.fact_weekly_stats(player_id, season, week, snaps, targets, air_yards, fantasy_pts)
        values %s
        on conflict (player_id, season, week) do update set
          targets = excluded.targets, air_yards = excluded.air_yards,
          fantasy_pts = excluded.fantasy_pts
    """, list(rows.values()))
    print(f"fact_weekly_stats upserted: {len(rows)} player-weeks (skipped {unmatched} rows without a sleeper id)")

    # --- FantasyCalc trade values: dynasty + redraft snapshots
    for fmt, flag in (("dynasty", "true"), ("redraft", "false")):
        data = json.loads(fetch(FCALC_URL.format(d=flag)).decode())
        vrows = [
            (str(it["player"]["sleeperId"]), fmt, it.get("value"),
             it.get("overallRank"), it.get("positionRank"), it.get("trend30Day"))
            for it in data if (it.get("player") or {}).get("sleeperId")
        ]
        execute_values(cur, """
            insert into fantasy.fact_trade_value(player_id, format, value, overall_rank, position_rank, trend_30d)
            values %s
            on conflict (player_id, as_of, format) do update set
              value = excluded.value, overall_rank = excluded.overall_rank,
              position_rank = excluded.position_rank, trend_30d = excluded.trend_30d
        """, vrows)
        print(f"fact_trade_value[{fmt}] upserted: {len(vrows)}")

    conn.commit()
    cur.close()
    conn.close()
    print("done.")


if __name__ == "__main__":
    main()
