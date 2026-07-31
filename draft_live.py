"""Live Sleeper draft console feed. Personal-use draft assistant.
Run:  DRAFT_ID=<id> python3 draft_live.py         (polls every 10s until draft complete)
      DRAFT_ID=<id> ONESHOT=1 python3 draft_live.py  (single pass, for testing)
Find your draft ids: curl https://api.sleeper.app/v1/user/<your_user_id>/drafts/nfl/2026
Writes /fast/apps/ff-coach/data/draft_live.json for draft.html.
"""
import json, os, sys, time, urllib.parse, urllib.request
import psycopg2
import psycopg2.extras

DRAFT_ID = os.environ.get("DRAFT_ID")
if DRAFT_ID is None:
    sys.exit("set DRAFT_ID (from sleeper draft URL or the drafts API)")
MY_USER = os.environ.get("SLEEPER_USER_ID", "1059846736459411456")
POLL = int(os.environ.get("POLL", "10"))
ONESHOT = os.environ.get("ONESHOT") == "1"
OUT = "/fast/apps/ff-coach/data/draft_live.json"
UA = {"User-Agent": "fantasy-warehouse-draft/1.0 (personal)"}

PW = open("/home/nick/docker-apps/secrets/postgres_central_password").read().strip()
DSN = f"postgresql://dingwall:{urllib.parse.quote(PW, safe='')}@127.0.0.1:5432/dingwall_hub"


def api(path):
    req = urllib.request.Request(f"https://api.sleeper.app/v1{path}", headers=UA)
    return json.load(urllib.request.urlopen(req, timeout=20))


def load_warehouse():
    conn = psycopg2.connect(DSN)
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("""
        select b.player_id, b.full_name, b.position, b.team,
               coalesce(b.redraft_value, 0) as rv, coalesce(b.dynasty_value, 0) as dv,
               b.ppr_2025, b.volatility, b.hype_gap,
               b.ecr, b.expert_spread
        from fantasy.v_draft_board b
        left join fantasy.draft_keepers k on k.player_id = b.player_id
        where k.player_id is null
        order by coalesce(b.redraft_value, 0) desc, coalesce(b.dynasty_value, 0) desc""")
    board = [dict(r) for r in cur.fetchall()]
    cur.execute("""
        select display_name, round, position, picks, pct_of_round
        from fantasy.v_draft_tendencies where league like 'Real Deal Grown%'""")
    tend = {}
    for r in cur.fetchall():
        tend.setdefault((r["display_name"], r["round"]), []).append(r)
    cur.execute("""
        select user_id, display_name from fantasy.dim_manager m
        join fantasy.dim_league l on l.league_id = m.league_id
        where l.season = 2026""")
    names = {r["user_id"]: r["display_name"] for r in cur.fetchall()}
    cur.close(); conn.close()
    return board, tend, names


def snake_slot(pick_no, teams):
    rnd = (pick_no - 1) // teams + 1
    pos = (pick_no - 1) % teams + 1
    slot = pos if rnd % 2 == 1 else teams - pos + 1
    return rnd, slot


def main():
    board, tend, names = load_warehouse()
    print(f"board {len(board)} players, tendencies for {len(tend)} manager-rounds")
    draft = api(f"/draft/{DRAFT_ID}")
    teams = int(draft.get("settings", {}).get("teams") or 12)
    order = draft.get("draft_order") or {}
    slot_of = {v: k for k, v in order.items()}
    my_slot = order.get(MY_USER)

    while True:
        picks = api(f"/draft/{DRAFT_ID}/picks") or []
        drafted = {p.get("player_id") for p in picks}
        mine = [p for p in picks if p.get("picked_by") == MY_USER]
        my_pos = {}
        for p in mine:
            md = p.get("metadata") or {}
            my_pos[md.get("position", "?")] = my_pos.get(md.get("position", "?"), 0) + 1

        avail = [b for b in board if b["player_id"] not in drafted]
        pick_no = len(picks) + 1
        rnd, slot = snake_slot(pick_no, teams)
        clock_uid = slot_of.get(slot)
        upcoming = []
        for off in range(0, 5):
            r2, s2 = snake_slot(pick_no + off, teams)
            uid = slot_of.get(s2)
            nm = names.get(uid, str(uid))
            tl = sorted(tend.get((nm, r2), []), key=lambda x: -x["pct_of_round"])
            hint = (tl[0]["position"] + " " + str(tl[0]["pct_of_round"]) + "%") if tl else "no read"
            upcoming.append({"pick": pick_no + off, "manager": nm,
                             "me": uid == MY_USER, "tendency": hint})
        threat_pos = [u["tendency"].split(" ")[0] for u in upcoming
                      if u["me"] == False and u["tendency"] != "no read"]
        best = []
        for b in avail[:18]:
            need = my_pos.get(b["position"], 0) < 2
            danger = threat_pos.count(b["position"])
            best.append({**b, "need": need, "danger": danger})
        board_rank = {b["player_id"]: i + 1 for i, b in enumerate(board)}
        steals = [b for b in avail[:60] if board_rank[b["player_id"]] <= pick_no - 8][:8]

        out = {"updated_at": time.strftime("%H:%M:%S"),
               "status": draft.get("status"), "pick_no": pick_no,
               "round": rnd, "on_clock": names.get(clock_uid, clock_uid),
               "my_turn": clock_uid == MY_USER, "my_roster": my_pos,
               "upcoming": upcoming, "best": best, "steals": steals}
        with open(OUT, "w") as f:
            json.dump(out, f, default=str)
        print(f"pick {pick_no} r{rnd} — on clock: {out['on_clock']} — wrote {OUT}")
        if ONESHOT or draft.get("status") == "complete":
            break
        time.sleep(POLL)
        draft = api(f"/draft/{DRAFT_ID}")


if __name__ == "__main__":
    main()
