"""League history v2: matchups, WEEKLY LINEUPS, drafts, traded picks -> warehouse."""
import json, os, time, urllib.request
import psycopg2
from psycopg2.extras import execute_values

API = "https://api.sleeper.app/v1"
UA = {"User-Agent": "fantasy-warehouse/1.2 (personal project)"}

DDL = """
create table if not exists fantasy.fact_matchup (
  league_id text, season int, week int, user_id text,
  matchup_id int, points numeric, primary key (league_id, week, user_id));
create table if not exists fantasy.fact_lineup (
  league_id text, season int, week int, user_id text, player_id text,
  started boolean, primary key (league_id, week, user_id, player_id));
create table if not exists fantasy.fact_draft_pick (
  draft_id text, league_id text, season int, round int, pick_no int,
  player_id text, user_id text, primary key (draft_id, pick_no));
create table if not exists fantasy.fact_traded_pick (
  league_id text, pick_season int, round int,
  original_user_id text, current_user_id text,
  primary key (league_id, pick_season, round, original_user_id));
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

    cur.execute("select league_id, season from fantasy.dim_league order by season")
    for lid, season in cur.fetchall():
        rosters = get(f"/league/{lid}/rosters") or []
        rmap = {r["roster_id"]: r.get("owner_id") for r in rosters}

        mrows, lrows = [], []
        for wk in range(1, 18):
            ms = get(f"/league/{lid}/matchups/{wk}") or []
            live = [m for m in ms if (m.get("points") or 0) > 0]
            if len(live) == 0:
                continue
            for m in live:
                uid = rmap.get(m.get("roster_id"))
                if uid is None:
                    continue
                mrows.append((lid, season, wk, uid, m.get("matchup_id"), m.get("points")))
                starters = set(m.get("starters") or [])
                for pid in (m.get("players") or []):
                    lrows.append((lid, season, wk, uid, pid, pid in starters))
            time.sleep(0.05)
        if mrows:
            execute_values(cur, """
                insert into fantasy.fact_matchup(league_id, season, week, user_id, matchup_id, points)
                values %s on conflict (league_id, week, user_id) do update set
                  matchup_id = excluded.matchup_id, points = excluded.points""", mrows)
        if lrows:
            execute_values(cur, """
                insert into fantasy.fact_lineup(league_id, season, week, user_id, player_id, started)
                values %s on conflict (league_id, week, user_id, player_id) do update set
                  started = excluded.started""", lrows)

        drows = []
        for d in get(f"/league/{lid}/drafts") or []:
            for p in get(f"/draft/{d['draft_id']}/picks") or []:
                drows.append((d["draft_id"], lid, season, p.get("round"),
                              p.get("pick_no"), p.get("player_id"), p.get("picked_by")))
            time.sleep(0.05)
        if drows:
            execute_values(cur, """
                insert into fantasy.fact_draft_pick(draft_id, league_id, season, round, pick_no, player_id, user_id)
                values %s on conflict (draft_id, pick_no) do update set
                  player_id = excluded.player_id, user_id = excluded.user_id""", drows)

        trows = {}
        for t in get(f"/league/{lid}/traded_picks") or []:
            orig, curr = rmap.get(t.get("roster_id")), rmap.get(t.get("owner_id"))
            if orig and curr:
                trows[(lid, int(t["season"]), t["round"], orig)] = (
                    lid, int(t["season"]), t["round"], orig, curr)
        if trows:
            execute_values(cur, """
                insert into fantasy.fact_traded_pick(league_id, pick_season, round, original_user_id, current_user_id)
                values %s on conflict (league_id, pick_season, round, original_user_id) do update set
                  current_user_id = excluded.current_user_id""", list(trows.values()))

        print(f"  {lid} ({season}): {len(mrows)} matchups, {len(lrows)} lineup slots, {len(drows)} picks")

    conn.commit()
    cur.close()
    conn.close()
    print("done.")


if __name__ == "__main__":
    main()
