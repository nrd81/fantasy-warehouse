"""Behavioral layer: Sleeper transaction history -> fantasy.fact_transaction.
Run with: python3 ingest_transactions.py   (env: DATABASE_URL)

Walks previous_league_id chains from every league in dim_league, so full
dynasty history loads automatically. Official Sleeper API, idempotent upserts.
One row per player-move: a trade yields multiple rows (adds + drops per side).
"""
import datetime, json, os, time, urllib.request
import psycopg2
from psycopg2.extras import execute_values

API = "https://api.sleeper.app/v1"
UA = {"User-Agent": "fantasy-warehouse/1.0 (personal project)"}

DDL = """
create table if not exists fantasy.fact_transaction (
  transaction_id text,
  league_id  text,
  season     int,
  week       int,
  type       text,          -- free_agent | waiver | trade | commissioner
  status     text,
  created_at timestamptz,
  user_id    text,          -- manager who gained (add) or lost (drop) the player
  player_id  text,
  action     text,          -- add | drop
  waiver_bid int,
  primary key (transaction_id, player_id, action)
);
"""


def get(path):
    req = urllib.request.Request(f"{API}{path}", headers=UA)
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2)


def main():
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    cur = conn.cursor()
    cur.execute(DDL)

    # Seed with known leagues, then walk previous_league_id chains back in time
    cur.execute("select league_id from fantasy.dim_league")
    queue = [r[0] for r in cur.fetchall()]
    seen, leagues = set(), []
    while queue:
        lid = queue.pop()
        if lid is None or lid in seen:
            continue
        seen.add(lid)
        lg = get(f"/league/{lid}")
        if lg is None:
            continue
        leagues.append(lg)
        prev = lg.get("previous_league_id")
        if prev and prev not in seen:
            queue.append(prev)
    leagues.sort(key=lambda x: x.get("season") or "")
    print(f"league chain: {len(leagues)} league-seasons discovered")

    total = 0
    for lg in leagues:
        lid = lg["league_id"]
        season = int(lg.get("season") or 0)
        cur.execute("""
            insert into fantasy.dim_league(league_id, season, name, total_rosters)
            values (%s, %s, %s, %s)
            on conflict (league_id) do update set
              season = excluded.season, name = excluded.name,
              total_rosters = excluded.total_rosters
        """, (lid, season, lg.get("name"), lg.get("total_rosters")))

        users = get(f"/league/{lid}/users") or []
        if users:
            execute_values(cur, """
                insert into fantasy.dim_manager(user_id, league_id, display_name, team_name)
                values %s
                on conflict (user_id, league_id) do update set
                  display_name = excluded.display_name, team_name = excluded.team_name
            """, [(u["user_id"], lid, u.get("display_name"),
                   (u.get("metadata") or {}).get("team_name")) for u in users])

        rosters = get(f"/league/{lid}/rosters") or []
        rmap = {r["roster_id"]: r.get("owner_id") for r in rosters}

        rows = {}
        for wk in range(1, 19):
            for t in get(f"/league/{lid}/transactions/{wk}") or []:
                tid = t.get("transaction_id")
                if tid is None:
                    continue
                created = t.get("created")
                ts = (datetime.datetime.fromtimestamp(created / 1000, datetime.timezone.utc)
                      if created else None)
                bid = (t.get("settings") or {}).get("waiver_bid")
                for action, field in (("add", "adds"), ("drop", "drops")):
                    for pid, rid in (t.get(field) or {}).items():
                        rows[(tid, pid, action)] = (
                            tid, lid, season, wk, t.get("type"), t.get("status"), ts,
                            rmap.get(rid) or t.get("creator"), pid, action,
                            bid if action == "add" else None,
                        )
            time.sleep(0.05)

        if rows:
            execute_values(cur, """
                insert into fantasy.fact_transaction(
                  transaction_id, league_id, season, week, type, status,
                  created_at, user_id, player_id, action, waiver_bid)
                values %s
                on conflict (transaction_id, player_id, action) do update set
                  status = excluded.status, user_id = excluded.user_id,
                  waiver_bid = excluded.waiver_bid
            """, list(rows.values()))
        total += len(rows)
        print(f"  {lg.get('name')} {season}: {len(rows)} player-moves")

    conn.commit()
    cur.close()
    conn.close()
    print(f"done. {total} player-moves total.")


if __name__ == "__main__":
    main()
