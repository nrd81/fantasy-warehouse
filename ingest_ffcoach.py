"""FF Coach behavioral profiles -> fantasy.manager_signal (json5 + fuzzy league match)."""
import json, os, re, sys
import json5
import psycopg2
from psycopg2.extras import execute_values

SRC = "/fast/apps/ff-coach/index.html"


def extract_block(s, name):
    m = re.search(r"const " + name + r"\s*=\s*([\[{])", s)
    if m is None:
        sys.exit(f"FATAL: {name} not found in {SRC}")
    open_ch = m.group(1)
    close_ch = "}" if open_ch == "{" else "]"
    i = m.end() - 1
    depth, in_str, quote, esc = 0, False, "", False
    for j in range(i, len(s)):
        c = s[j]
        if in_str:
            if esc: esc = False
            elif c == "\\": esc = True
            elif c == quote: in_str = False
            continue
        if c in "'\"":
            in_str, quote = True, c
        elif c == open_ch: depth += 1
        elif c == close_ch:
            depth -= 1
            if depth == 0:
                return s[i:j + 1]
    sys.exit(f"FATAL: unbalanced braces for {name}")


def norm(x):
    return re.sub(r"[^a-z0-9]", "", str(x).lower())


def main():
    s = open(SRC, encoding="utf-8", errors="replace").read()
    leagues = json5.loads(extract_block(s, "LEAGUES"))
    profiles = json5.loads(extract_block(s, "PROFILES"))

    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    cur = conn.cursor()
    cur.execute("select league_id, name, season from fantasy.dim_league")
    dim = cur.fetchall()
    known_ids = {r[0] for r in dim}

    lid_of = {}
    for item in leagues:
        vals = [str(v) for v in item.values()]
        code = next((v for v in vals if re.fullmatch(r"L\d+", v)), None)
        if code is None:
            continue
        direct = next((v for v in vals if v in known_ids), None)
        if direct:
            lid_of[code] = direct
            continue
        best = None
        for lid, nm, season in dim:
            toks = [t for t in re.split(r"[^a-z0-9]+", nm.lower()) if len(t) > 2]
            for v in vals:
                nv = norm(v)
                score = sum(1 for t in toks if t in nv) / max(len(toks), 1)
                if score >= 0.5 and (best is None or (score, season) > (best[1], best[2])):
                    best = (lid, score, season, nm)
        if best:
            lid_of[code] = best[0]
            print(f"  {code} -> {best[3]} (season {best[2]}, match {best[1]:.0%})")
    if not lid_of:
        sys.exit("FATAL: no league codes resolved")

    rows, signames = [], set()
    for prof in profiles.values():
        uid = str(prof.get("user_id") or "")
        lid = lid_of.get(prof.get("league"))
        if not uid or not lid:
            continue
        for sig, d in (prof.get("signals") or {}).items():
            if not isinstance(d, dict):
                continue
            signames.add(sig)
            raw = json.dumps({k: d.get(k) for k in ("raw_fmt", "z", "n", "verdict", "low_n")}
                             | {"src": "ffcoach"})
            rows.append((uid, lid, sig, d.get("pct"), raw))
    if len(rows) < 20:
        sys.exit(f"FATAL: only {len(rows)} signal rows parsed - structure changed?")

    cur.execute("delete from fantasy.manager_signal where signal = any(%s)", (list(signames),))
    execute_values(cur, """
        insert into fantasy.manager_signal(user_id, league_id, signal, pct, raw)
        values %s
        on conflict (user_id, league_id, signal) do update set
          pct = excluded.pct, raw = excluded.raw, updated_at = now()
    """, rows)
    print(f"manager_signal: {len(rows)} FF Coach rows across {len(signames)} signals")
    conn.commit()
    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
