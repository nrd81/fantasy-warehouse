"""fantasy.fact_auction: winning bids from Grown Man auction drafts (all seasons).
Walks the league chain, loads every auction-type draft's picks with amounts.
Idempotent; re-run on draft day 2026 to capture the live/entered results.
"""
import json, urllib.parse, urllib.request
import psycopg2
from psycopg2.extras import execute_values

PW = open("/home/nick/docker-apps/secrets/postgres_central_password").read().strip()
DSN = f"postgresql://dingwall:{urllib.parse.quote(PW, safe='')}@127.0.0.1:5432/dingwall_hub"
API = "https://api.sleeper.app/v1"
ME = "1059846736459411456"

DDL = """create table if not exists fantasy.fact_auction (
  draft_id text, season int, pick_no int, player_id text, user_id text, amount int,
  primary key (draft_id, pick_no))"""


def get(p):
    req = urllib.request.Request(API + p, headers={"User-Agent": "fantasy-warehouse/1.1"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def main():
    conn = psycopg2.connect(DSN)
    cur = conn.cursor()
    cur.execute(DDL)

    chain, seen = [], set()
    for lg in get(f"/user/{ME}/leagues/nfl/2026"):
        if 'Dynasty' in lg['name']:
            continue
        lid = lg['league_id']
        while lid and lid not in seen:
            seen.add(lid)
            chain.append(lid)
            lid = (get(f"/league/{lid}") or {}).get("previous_league_id")

    total = 0
    for L in chain:
        for d in get(f"/league/{L}/drafts"):
            if d.get("type") != "auction":
                continue
            picks = get(f"/draft/{d['draft_id']}/picks") or []
            rows = []
            for p in picks:
                amt = (p.get("metadata") or {}).get("amount")
                rows.append((d["draft_id"], int(d.get("season") or 0), p.get("pick_no"),
                             p.get("player_id"), p.get("picked_by"),
                             int(amt) if amt is not None else None))
            if rows:
                execute_values(cur, """
                    insert into fantasy.fact_auction(draft_id, season, pick_no, player_id, user_id, amount)
                    values %s
                    on conflict (draft_id, pick_no) do update set
                      player_id = excluded.player_id, user_id = excluded.user_id,
                      amount = excluded.amount
                """, rows)
            total += len(rows)
            print(f"  season {d.get('season')}: {len(rows)} auction picks loaded")
    conn.commit()
    conn.close()
    print(f"done. {total} auction picks total.")


if __name__ == "__main__":
    main()
