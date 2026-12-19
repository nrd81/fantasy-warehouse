"""Phase 2 (hardened): external feeds -> fantasy warehouse.
Modes: VALUES_ONLY=1 -> market values only (daily). STATS_SEASON=N -> pin season.
Fails LOUDLY (nonzero exit) if a source returns implausibly little data.
"""
import csv, datetime, io, json, os, sys, urllib.request
import psycopg2
from psycopg2.extras import execute_values

VALUES_ONLY = os.environ.get("VALUES_ONLY") == "1"
YEAR = datetime.date.today().year
SEASONS = [int(os.environ["STATS_SEASON"])] if os.environ.get("STATS_SEASON") else [YEAR, YEAR - 1]
UA = {"User-Agent": "fantasy-warehouse/1.1 (personal project)"}

STATS_PATTERNS = [
    "https://github.com/nflverse/nflverse-data/releases/download/player_stats/player_stats_{s}.csv",
    "https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{s}.csv",
    "https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_reg_{s}.csv",
]
XWALK_URL = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/db_playerids.csv"
FCALC_URL = "https://api.fantasycalc.com/values/current?isDynasty={d}&numQbs=1&numTeams=12&ppr=1"


def fetch(url):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=120).read()


def fetch_stats():
    for season in SEASONS:
        for pat in STATS_PATTERNS:
            u = pat.format(s=season)
            try:
                data = fetch(u)
                head = data[:2000].decode("utf-8", "replace")
                if len(data) > 200_000 and "player_id" in head:
                    print(f"stats source OK: season {season} ({len(data)/1e6:.1f} MB)")
                    return season, data
                print(f"skipped (too small / wrong shape): {u}")
            except Exception as e:
                print(f"skipped ({e}): {u}")
    sys.exit("FATAL: no working nflverse stats URL for any candidate season")


def pick(row, *names):
    for n in names:
        v = row.get(n)
        if v not in (None, "", "NA"):
            return v
    return None


def parse_crosswalk(text):
    """DynastyProcess db_playerids.csv text -> (gsis->sleeper map, sleeper_id -> dim_id_map row)."""
    xw, idrows = {}, {}
    for row in csv.DictReader(io.StringIO(text)):
        g, s = pick(row, "gsis_id"), pick(row, "sleeper_id")
        if s:
            idrows[s.strip()] = (s.strip(), g.strip() if g else None,
                                 (pick(row, "fantasypros_id") or None),
                                 (pick(row, "merge_name") or None))
        if g and s:
            xw[g.strip()] = s.strip()
    return xw, idrows


def parse_stats(text, xw, season):
    """nflverse weekly-stats CSV text -> ({(sleeper_id, season, week): row}, unmatched count).

    Regular-season rows only; rows whose gsis id is not in the crosswalk are counted, not loaded.
    """
    rows, unmatched = {}, 0
    for r in csv.DictReader(io.StringIO(text)):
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
        key = (sid, season, int(wk))
        rows[key] = key + (None, pick(r, "targets"),
                           pick(r, "receiving_air_yards", "air_yards"),
                           pick(r, "fantasy_points_ppr", "fantasy_points"),
                           pick(r, "passing_yards"), pick(r, "rushing_yards"), pick(r, "receiving_yards"),
                           pick(r, "recent_team", "team"), pick(r, "opponent_team"))
    return rows, unmatched


def main():
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    cur = conn.cursor()

    if not VALUES_ONLY:
        xw, idrows = parse_crosswalk(fetch(XWALK_URL).decode("utf-8", "replace"))
        if len(xw) < 3000:
            sys.exit(f"FATAL: crosswalk suspiciously small ({len(xw)} rows)")
        print(f"crosswalk: {len(xw)} gsis->sleeper mappings")
        cur.execute("""create table if not exists fantasy.dim_id_map (
            sleeper_id text primary key, gsis_id text, fantasypros_id text, merge_name text)""")
        execute_values(cur, """
            insert into fantasy.dim_id_map(sleeper_id, gsis_id, fantasypros_id, merge_name)
            values %s
            on conflict (sleeper_id) do update set gsis_id = excluded.gsis_id,
              fantasypros_id = excluded.fantasypros_id, merge_name = excluded.merge_name
        """, list(idrows.values()))
        print(f"dim_id_map upserted: {len(idrows)}")

        season, blob = fetch_stats()
        rows, unmatched = parse_stats(blob.decode("utf-8", "replace"), xw, season)
        if len(rows) < 1000:
            sys.exit(f"FATAL: only {len(rows)} stat rows parsed - refusing to load")
        execute_values(cur, """
            insert into fantasy.fact_weekly_stats(
              player_id, season, week, snaps, targets, air_yards, fantasy_pts,
              pass_yds, rush_yds, rec_yds, team, opponent)
            values %s
            on conflict (player_id, season, week) do update set
              targets = excluded.targets, air_yards = excluded.air_yards,
              fantasy_pts = excluded.fantasy_pts,
              pass_yds = excluded.pass_yds, rush_yds = excluded.rush_yds, rec_yds = excluded.rec_yds,
              team = excluded.team, opponent = excluded.opponent
        """, list(rows.values()))
        print(f"fact_weekly_stats upserted: {len(rows)} (skipped {unmatched} without sleeper id)")

    for fmt, flag in (("dynasty", "true"), ("redraft", "false")):
        data = json.loads(fetch(FCALC_URL.format(d=flag)).decode())
        prows = [(str(it["player"]["sleeperId"]), fmt, it.get("value"),
                  it.get("overallRank"), it.get("positionRank"), it.get("trend30Day"))
                 for it in data if (it.get("player") or {}).get("sleeperId")]
        krows = [((it.get("player") or {}).get("name"), fmt, it.get("value"))
                 for it in data
                 if (it.get("player") or {}).get("sleeperId") is None
                 and (it.get("player") or {}).get("name")]
        if len(prows) < 100:
            sys.exit(f"FATAL: FantasyCalc[{fmt}] returned only {len(prows)} players")
        execute_values(cur, """
            insert into fantasy.fact_trade_value(player_id, format, value, overall_rank, position_rank, trend_30d)
            values %s
            on conflict (player_id, as_of, format) do update set
              value = excluded.value, overall_rank = excluded.overall_rank,
              position_rank = excluded.position_rank, trend_30d = excluded.trend_30d
        """, prows)
        if krows:
            execute_values(cur, """
                insert into fantasy.fact_pick_value(pick_name, format, value)
                values %s
                on conflict (pick_name, as_of, format) do update set value = excluded.value
            """, krows)
        print(f"fact_trade_value[{fmt}]: {len(prows)} players, {len(krows)} picks")

    conn.commit()
    cur.close()
    conn.close()
    print("done.")


if __name__ == "__main__":
    main()
