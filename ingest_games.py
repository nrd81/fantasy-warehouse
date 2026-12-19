"""NFL game context -> fantasy.dim_game (nfldata games.csv: venue, roof, surface, temp, wind)."""
import csv, io, os, sys, urllib.request
import psycopg2
from psycopg2.extras import execute_values

URL = "https://github.com/nflverse/nfldata/raw/master/data/games.csv"
UA = {"User-Agent": "fantasy-warehouse/1.2 (personal project)"}
MIN_SEASON = int(os.environ.get("GAMES_MIN_SEASON", "2022"))

DDL = """
create table if not exists fantasy.dim_game (
  game_id text primary key, season int, week int, gameday date,
  home_team text, away_team text, roof text, surface text,
  temp numeric, wind numeric
);
"""


def _clean(row, key):
    """Return the CSV value, or None for blanks / the literal "NA"."""
    v = row.get(key)
    return v if v not in (None, "", "NA") else None


def parse_games(body, min_season):
    """Parse the nfldata games.csv text into dim_game rows (regular season, min_season and later)."""
    rows = []
    for r in csv.DictReader(io.StringIO(body)):
        try:
            season = int(r.get("season") or 0)
        except ValueError:
            continue
        if season < min_season or (r.get("game_type") or "REG") not in ("REG",):
            continue
        rows.append((r.get("game_id"), season, int(r.get("week") or 0), _clean(r, "gameday"),
                     r.get("home_team"), r.get("away_team"), _clean(r, "roof"), _clean(r, "surface"),
                     _clean(r, "temp"), _clean(r, "wind")))
    return rows


def main():
    req = urllib.request.Request(URL, headers=UA)
    body = urllib.request.urlopen(req, timeout=120).read().decode("utf-8", "replace")
    rows = parse_games(body, MIN_SEASON)
    if len(rows) < 500:
        sys.exit(f"FATAL: only {len(rows)} games parsed")
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    cur = conn.cursor()
    cur.execute(DDL)
    execute_values(cur, """
        insert into fantasy.dim_game(game_id, season, week, gameday, home_team, away_team, roof, surface, temp, wind)
        values %s on conflict (game_id) do update set
          roof = excluded.roof, surface = excluded.surface,
          temp = excluded.temp, wind = excluded.wind""", rows)
    print(f"dim_game upserted: {len(rows)} games ({MIN_SEASON}+)")
    conn.commit(); cur.close(); conn.close()


if __name__ == "__main__":
    main()
