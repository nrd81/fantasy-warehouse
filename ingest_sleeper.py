#!/usr/bin/env python3
"""
Ingest Sleeper league/roster/player data into postgres-central (fantasy schema).

Official Sleeper API — no scraping, no auth needed for reads.
Secrets stay in env: set DATABASE_URL (postgres). User ID defaults to the one
FF Coach already uses; override via SLEEPER_USER_ID / SLEEPER_SEASON.

Run:  DATABASE_URL=postgresql://user:pass@host:5432/db  python3 ingest_sleeper.py
Deps: psycopg2-binary   (pip install psycopg2-binary --break-system-packages)
"""
import os, json, urllib.request
import psycopg2
from psycopg2.extras import execute_values

USER_ID = os.environ.get("SLEEPER_USER_ID")   # your Sleeper user id (find it: GET /v1/user/<username>)
if USER_ID is None:
    raise SystemExit("Set SLEEPER_USER_ID in the environment (see README).")
SEASON  = int(os.environ.get("SLEEPER_SEASON", "2026"))
API     = "https://api.sleeper.app/v1"


def get(path):
    with urllib.request.urlopen(f"{API}{path}", timeout=30) as r:
        return json.load(r)


def main():
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    cur = conn.cursor()

    leagues = get(f"/user/{USER_ID}/leagues/nfl/{SEASON}")
    print(f"{len(leagues)} leagues for user {USER_ID}, season {SEASON}")

    # Player universe (~5 MB) -> dim_player
    players = get("/players/nfl")
    prows = [
        (pid, p.get("full_name"), p.get("position"), p.get("team"), p.get("status"))
        for pid, p in players.items() if isinstance(p, dict)
    ]
    execute_values(cur, """
        insert into fantasy.dim_player(player_id, full_name, position, team, status)
        values %s
        on conflict (player_id) do update set
          full_name = excluded.full_name, position = excluded.position,
          team = excluded.team, status = excluded.status, updated_at = now()
    """, prows)
    print(f"  dim_player upserted: {len(prows)}")

    for lg in leagues:
        lid = lg["league_id"]
        cur.execute("""
            insert into fantasy.dim_league(league_id, season, name, total_rosters)
            values (%s, %s, %s, %s)
            on conflict (league_id) do update set
              name = excluded.name, total_rosters = excluded.total_rosters
        """, (lid, SEASON, lg.get("name"), lg.get("total_rosters")))

        users = get(f"/league/{lid}/users")
        urows = [
            (u["user_id"], lid, u.get("display_name"),
             (u.get("metadata") or {}).get("team_name"))
            for u in users
        ]
        execute_values(cur, """
            insert into fantasy.dim_manager(user_id, league_id, display_name, team_name)
            values %s
            on conflict (user_id, league_id) do update set
              display_name = excluded.display_name, team_name = excluded.team_name
        """, urows)

        rosters = get(f"/league/{lid}/rosters")
        rrows = [
            (lid, r.get("owner_id"), pid, "bench")
            for r in rosters for pid in (r.get("players") or [])
        ]
        if rrows:
            cur.execute("delete from fantasy.fact_roster where league_id = %s", (lid,))
            execute_values(cur, """
                insert into fantasy.fact_roster(league_id, user_id, player_id, slot)
                values %s on conflict do nothing
            """, rrows)
        print(f"  {lg.get('name')}: {len(urows)} managers, {len(rrows)} roster slots")

    conn.commit()
    cur.close()
    conn.close()
    print("done.")


if __name__ == "__main__":
    main()
