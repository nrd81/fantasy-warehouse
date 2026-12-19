"""Draft-pick market values: DynastyProcess values-picks.csv (ECR ranks)
converted to FantasyCalc-scale values via the warehouse's own rank->value curve.
Run with: python3 ingest_picks.py   (env: DATABASE_URL)
"""
import csv, io, os, sys, urllib.request
import psycopg2
from psycopg2.extras import execute_values

URL = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/values-picks.csv"
UA = {"User-Agent": "fantasy-warehouse/1.1 (personal project)"}


def parse_pick_rows(body, curve):
    """Map DynastyProcess pick ECR ranks onto the warehouse rank->value curve.

    curve is {overall_rank: value}. Ranks are clamped to [1, max rank]; a rank with no
    exact entry takes the value of the nearest rank that has one.
    """
    max_rank = max(curve)
    rows = []
    for r in csv.DictReader(io.StringIO(body)):
        name, ecr = r.get("player"), r.get("ecr_1qb")
        if not name or not ecr or ecr == "NA":
            continue
        rank = min(max(int(round(float(ecr))), 1), max_rank)
        val = curve.get(rank)
        if val is None:
            near = min(curve, key=lambda k: abs(k - rank))
            val = curve[near]
        rows.append((name, "dynasty", val))
    return rows


def main():
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    cur = conn.cursor()

    cur.execute("""
        select overall_rank, value from fantasy.fact_trade_value
        where format = 'dynasty' and as_of = (select max(as_of) from fantasy.fact_trade_value)
    """)
    curve = dict(cur.fetchall())
    if len(curve) < 100:
        sys.exit("FATAL: dynasty value curve too small - run ingest_external first")

    req = urllib.request.Request(URL, headers=UA)
    body = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
    rows = parse_pick_rows(body, curve)
    if len(rows) < 40:
        sys.exit(f"FATAL: only {len(rows)} pick rows parsed")
    execute_values(cur, """
        insert into fantasy.fact_pick_value(pick_name, format, value)
        values %s
        on conflict (pick_name, as_of, format) do update set value = excluded.value
    """, rows)
    print(f"fact_pick_value upserted: {len(rows)} picks")
    conn.commit()
    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
