"""FantasyPros expert consensus -> fantasy.fact_expert_rank.
API mode: FANTASYPROS_API_KEY= line in ~/docker-apps/scripts/secrets.conf,
tried against multiple known endpoint bases (paths have changed over time).
CSV mode: newest export in ~/fantasy-warehouse/imports/ if API fails.
Idempotent daily-snapshot upserts; FATAL if fewer than 50 players map.
"""
import csv, datetime, glob, io, json, os, re, sys, urllib.parse, urllib.request
import psycopg2
from psycopg2.extras import execute_values

YEAR = int(os.environ.get("FP_SEASON", datetime.date.today().year))
HOME = os.path.expanduser("~")
SECRETS = f"{HOME}/docker-apps/scripts/secrets.conf"
IMPORTS = f"{HOME}/fantasy-warehouse/imports"
XWALK_URL = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/db_playerids.csv"
UA = {"User-Agent": "fantasy-warehouse/1.1 (personal project)"}

API_CANDIDATES = [
    "https://api.fantasypros.com/public/v2/json/nfl/{y}/consensus-rankings?type=draft&scoring=PPR&position=ALL",
    "https://api.fantasypros.com/v2/json/nfl/{y}/consensus-rankings?type=draft&scoring=PPR&position=ALL",
    "https://partners.fantasypros.com/api/v1/consensus-rankings.php?sport=NFL&year={y}&week=0&position=ALL&type=draft&scoring=PPR",
]

DDL = """
create table if not exists fantasy.fact_expert_rank (
  player_id text,
  as_of     date not null default current_date,
  scope     text not null default 'draft',
  ecr       int,
  best      int,
  worst     int,
  sd        numeric,
  primary key (player_id, as_of, scope)
);
"""


def dsn():
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    pw = open(f"{HOME}/docker-apps/secrets/postgres_central_password").read().strip()
    return f"postgresql://dingwall:{urllib.parse.quote(pw, safe='')}@127.0.0.1:5432/dingwall_hub"


def api_key():
    k = os.environ.get("FANTASYPROS_API_KEY")
    if k:
        return k.strip()
    try:
        for line in open(SECRETS):
            if line.startswith("FANTASYPROS_API_KEY="):
                k = line.split("=", 1)[1].strip()
                if k and "<" not in k:
                    return k
    except FileNotFoundError:
        pass
    return None


def norm(s):
    s = re.sub(r"[^a-z ]", "", (s or "").lower())
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv", "v"))


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def fetch(url, headers=None):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    return urllib.request.urlopen(req, timeout=60).read()


def load_crosswalk():
    fp_map, name_map = {}, {}
    for row in csv.DictReader(io.StringIO(fetch(XWALK_URL).decode("utf-8", "replace"))):
        sid = (row.get("sleeper_id") or "").strip()
        if not sid:
            continue
        fp = (row.get("fantasypros_id") or "").strip()
        if fp:
            fp_map[fp] = sid
        mn = norm(row.get("merge_name") or row.get("name") or "")
        if mn:
            name_map.setdefault(mn, sid)
    print(f"crosswalk: {len(fp_map)} fp ids, {len(name_map)} names")
    return fp_map, name_map


def try_api(key):
    for pat in API_CANDIDATES:
        url = pat.format(y=YEAR)
        base = url.split("?")[0]
        try:
            data = json.loads(fetch(url, {"x-api-key": key}).decode("utf-8", "replace"))
            players = data.get("players") or []
            if players:
                print(f"API OK ({len(players)} players): {base}")
                return players
            print(f"API answered but no players key: {base}")
        except Exception as e:
            print(f"API failed ({e}): {base}")
    return None


def rows_from_api(players, fp_map, name_map):
    out = {}
    for p in players:
        sid = fp_map.get(str(p.get("player_id") or "")) or name_map.get(norm(p.get("player_name")))
        if not sid:
            continue
        ecr = num(p.get("rank_ecr"))
        best, worst = num(p.get("rank_min")), num(p.get("rank_max"))
        out.setdefault(sid, (sid, "draft",
                             int(ecr) if ecr else None,
                             int(best) if best else None,
                             int(worst) if worst else None,
                             num(p.get("rank_std"))))
    print(f"API mapped {len(out)} of {len(players)} players")
    return list(out.values())


def rows_from_csv(fp_map, name_map):
    files = sorted(glob.glob(f"{IMPORTS}/*.csv"), key=os.path.getmtime, reverse=True)
    if not files:
        return None
    path = files[0]
    print(f"CSV mode: {os.path.basename(path)}")
    out, total = {}, 0
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rd = csv.DictReader(fh)
        cols = {(c or "").lower().strip().strip('"'): c for c in (rd.fieldnames or [])}

        def col(row, *names):
            for n in names:
                c = cols.get(n)
                if c and row.get(c) not in (None, ""):
                    return row[c]
            return None

        for row in rd:
            total += 1
            nm = col(row, "player name", "player", "overall", "name")
            sid = name_map.get(norm(nm))
            if not sid:
                continue
            ecr = num(col(row, "rk", "rank", "ecr"))
            best, worst = num(col(row, "best")), num(col(row, "worst"))
            out.setdefault(sid, (sid, "draft",
                                 int(ecr) if ecr else None,
                                 int(best) if best else None,
                                 int(worst) if worst else None,
                                 num(col(row, "std dev", "std.dev", "std deviation", "std"))))
    print(f"CSV mapped {len(out)} of {total} rows")
    return list(out.values())


def main():
    fp_map, name_map = load_crosswalk()
    key = api_key()
    rows, src = None, None
    if key:
        players = try_api(key)
        if players:
            rows, src = rows_from_api(players, fp_map, name_map), "API"
    else:
        print("no clean FANTASYPROS_API_KEY line in secrets.conf")
    if not rows:
        rows, src = rows_from_csv(fp_map, name_map), "CSV"
    if rows is None:
        sys.exit("NO SOURCE: API failed and no CSVs in ~/fantasy-warehouse/imports/")
    if len(rows) < 50:
        sys.exit(f"FATAL: only {len(rows)} players mapped - refusing to load")

    conn = psycopg2.connect(dsn())
    cur = conn.cursor()
    cur.execute(DDL)
    execute_values(cur, """
        insert into fantasy.fact_expert_rank(player_id, scope, ecr, best, worst, sd)
        values %s
        on conflict (player_id, as_of, scope) do update set
          ecr = excluded.ecr, best = excluded.best,
          worst = excluded.worst, sd = excluded.sd
    """, rows)
    conn.commit()
    cur.close()
    conn.close()
    print(f"{src} draft rankings loaded: {len(rows)} players -> fact_expert_rank")


if __name__ == "__main__":
    main()
