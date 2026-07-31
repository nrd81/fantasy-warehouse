"""Monte Carlo simulator for the Grown Man keeper draft (Aug 29 2026).
Rivals draft via their OBSERVED round-position tendencies (v_draft_tendencies),
blended 70/30 with league-average behavior, choosing among the top available
at the chosen position with value-weighted noise. You draft via your own
observed script. Excludes fantasy.draft_keepers if the table exists.

Outputs /fast/apps/ff-coach/data/draft_sim.json + a terminal strategy summary.
Env: SIMS (default 1000) · SLOT (1-based, overrides Sleeper draft_order) · DRAFT_ID
"""
import json, math, os, random, datetime, urllib.parse, urllib.request
import psycopg2, psycopg2.extras

PW = open("/home/nick/docker-apps/secrets/postgres_central_password").read().strip()
DSN = f"postgresql://dingwall:{urllib.parse.quote(PW, safe='')}@127.0.0.1:5432/dingwall_hub"
ME_ID = "1059846736459411456"
API = "https://api.sleeper.app/v1"
SIMS = int(os.environ.get("SIMS", 1000))
OUT = "/fast/apps/ff-coach/data/draft_sim.json"

DEFAULT_W = {1: {'RB': 45, 'WR': 40, 'TE': 10, 'QB': 5},
             2: {'RB': 40, 'WR': 40, 'TE': 10, 'QB': 10},
             3: {'RB': 35, 'WR': 35, 'TE': 12, 'QB': 18}}
LATE_W = {'RB': 30, 'WR': 34, 'QB': 18, 'TE': 18}
CAPS = {'QB': 3, 'RB': 7, 'WR': 8, 'TE': 3}


def get(path):
    req = urllib.request.Request(API + path, headers={"User-Agent": "fantasy-warehouse/1.1"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def main():
    conn = psycopg2.connect(DSN)
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    cur.execute("select league_id from fantasy.dim_league where season = 2026 and name not like 'Dynasty%' limit 1")
    lid = cur.fetchone()["league_id"]
    did = os.environ.get("DRAFT_ID") or get(f"/league/{lid}/drafts")[0]["draft_id"]
    dobj = get(f"/draft/{did}")
    rounds = int((dobj.get("settings") or {}).get("rounds") or 15)
    teams = int((dobj.get("settings") or {}).get("teams") or 12)
    order = dobj.get("draft_order") or {}

    cur.execute("""select b.player_id, b.full_name, b.position,
                          coalesce(b.redraft_value, 0) as val, b.ecr
                   from fantasy.v_draft_board b
                   where coalesce(b.redraft_value, 0) > 0
                     and b.position in ('QB','RB','WR','TE')
                   order by val desc limit 320""")
    board = cur.fetchall()

    try:
        cur.execute("select player_id from fantasy.draft_keepers")
        keep = {r["player_id"] for r in cur.fetchall()}
        board = [b for b in board if b["player_id"] not in keep]
        print(f"keepers excluded: {len(keep)}")
    except Exception:
        conn.rollback()
        print("no fantasy.draft_keepers table yet - simulating full board")

    cur.execute("select display_name, round, position, pct_of_round from fantasy.v_draft_tendencies")
    tend = {}
    for r in cur.fetchall():
        tend.setdefault(r["display_name"], {}).setdefault(int(r["round"]), {})[r["position"]] = float(r["pct_of_round"])

    cur.execute("select user_id, display_name from fantasy.dim_manager where league_id = %s", (lid,))
    mgrs = {r["user_id"]: r["display_name"] for r in cur.fetchall()}
    me_name = mgrs.get(ME_ID, "DrChino")

    my_slot = int(os.environ.get("SLOT", 0)) or (int(order[ME_ID]) if order.get(ME_ID) else 0)
    slot_map = {int(s): mgrs.get(u, u) for u, s in order.items()} if order else {}

    def snake(pick_no):
        rnd = (pick_no - 1) // teams + 1
        idx = (pick_no - 1) % teams
        return rnd, (idx + 1 if rnd % 2 == 1 else teams - idx)

    def pick_for(name, rnd, avail, roster):
        base = tend.get(name, {}).get(rnd) or dict(DEFAULT_W.get(rnd, LATE_W))
        dflt = DEFAULT_W.get(rnd, LATE_W)
        w = {}
        for pos in ('QB', 'RB', 'WR', 'TE'):
            w[pos] = 0.7 * base.get(pos, 0) + 0.3 * dflt.get(pos, 5)
            if roster.get(pos, 0) >= CAPS[pos]:
                w[pos] = 0.01
            if not any(p["position"] == pos for p in avail):
                w[pos] = 0
        tot = sum(w.values()) or 1
        x, acc, chosen = random.random() * tot, 0, 'WR'
        for pos, ww in w.items():
            acc += ww
            if x <= acc:
                chosen = pos
                break
        cands = [p for p in avail if p["position"] == chosen][:5] or avail[:5]
        return random.choices(cands, weights=[math.exp(-i * 0.55) for i in range(len(cands))])[0]

    my_picks = []
    if my_slot:
        for rnd in range(1, min(rounds, 10) + 1):
            base = (rnd - 1) * teams
            my_picks.append(base + (my_slot if rnd % 2 == 1 else teams - my_slot + 1))
    ref_picks = my_picks[:8] if my_picks else [15, 27, 39, 51, 63, 75, 90, 105]

    watch = board[:120]
    avail_ct = {p["player_id"]: [0] * len(ref_picks) for p in watch}
    my_best = {pk: {} for pk in ref_picks}
    rb_gone_r2 = 0

    for s in range(SIMS):
        if slot_map:
            smap = dict(slot_map)
        else:
            names = list(mgrs.values())
            random.shuffle(names)
            smap = {i + 1: names[i % len(names)] for i in range(teams)}
        avail = list(board)
        rosters = {n: {} for n in smap.values()}
        taken_at = {}
        for pick_no in range(1, rounds * teams + 1):
            if not avail:
                break
            rnd, slot = snake(pick_no)
            name = smap[slot]
            if pick_no in my_best and avail:
                top = avail[0]
                k = top["full_name"] + "|" + top["position"]
                my_best[pick_no][k] = my_best[pick_no].get(k, 0) + 1
            p = pick_for(name, rnd, avail, rosters[name])
            avail.remove(p)
            rosters[name][p["position"]] = rosters[name].get(p["position"], 0) + 1
            taken_at[p["player_id"]] = pick_no
        rb_gone_r2 += sum(1 for pid, pk in taken_at.items() if pk <= 2 * teams
                          and next((b for b in board if b["player_id"] == pid), {}).get("position") == 'RB')
        for i, rp in enumerate(ref_picks):
            for p in watch:
                if taken_at.get(p["player_id"], 10 ** 9) > rp:
                    avail_ct[p["player_id"]][i] += 1

    availability = [{"full_name": p["full_name"], "position": p["position"],
                     "val": int(p["val"]), "ecr": p["ecr"],
                     "pct": [round(100 * c / SIMS) for c in avail_ct[p["player_id"]]]}
                    for p in watch]
    best_out = {str(pk): sorted(v.items(), key=lambda kv: -kv[1])[:5] for pk, v in my_best.items()}

    with open(OUT, "w") as f:
        json.dump({"generated_at": datetime.datetime.now().isoformat(timespec="minutes"),
                   "sims": SIMS, "my_slot": my_slot, "teams": teams, "rounds": rounds,
                   "ref_picks": ref_picks, "availability": availability,
                   "my_best": best_out,
                   "avg_rb_gone_by_r2": round(rb_gone_r2 / SIMS, 1)}, f, default=str)

    print(f"\n=== {SIMS} simulated drafts · slot {'#' + str(my_slot) if my_slot else 'UNKNOWN (order not posted; using neutral picks)'} ===")
    print(f"avg RBs gone by end of round 2: {rb_gone_r2 / SIMS:.1f}")
    for i, rp in enumerate(ref_picks[:6]):
        rnd, _ = snake(rp)
        top5 = sorted(my_best[rp].items(), key=lambda kv: -kv[1])[:5]
        names = ", ".join(f"{k.split('|')[0]} {round(100 * v / SIMS)}%" for k, v in top5)
        print(f"pick {rp} (R{rnd}): best available -> {names}")
    print("\nsurvival check (chance still available at your picks):")
    for p in availability[:25]:
        print(f"  {p['full_name']:<24}{p['position']:<4}" + " ".join(f"{x:>3}%" for x in p["pct"]))
    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
