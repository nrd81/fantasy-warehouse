# Fantasy Warehouse — SQL Starter Cheat Sheet

Your data, live in `postgres-central` (`dingwall_hub` → schema `fantasy`). Every query below runs against your real leagues.

## Two ways to run queries

**pgAdmin (visual, recommended for learning)** — `http://192.168.51.83:5050`
Login: `nick@thedingwalls.com` + the password in `~/docker-apps/secrets/pgadmin_password` (on the VM).
First time: right-click **Servers → Register → Server**, then:
- Name: `postgres-central`
- Connection tab → Host: `postgres-central`, Port: `5432`, DB: `dingwall_hub`, User: `dingwall`, Password: contents of `~/docker-apps/secrets/postgres_central_password`
Then open **Query Tool** (⚡ icon) on `dingwall_hub` and paste away.

**Terminal (fast)** — on the VM:
```bash
docker exec -it postgres-central psql -U dingwall -d dingwall_hub
```
Useful psql commands: `\dt fantasy.*` (list tables), `\d fantasy.dim_player` (describe), `\q` (quit).

## What you built (30-second version)

A **star schema**: small descriptive **dimension** tables (`dim_player`, `dim_league`, `dim_manager` — "who/what") surrounded by **fact** tables (`fact_roster`, later `fact_weekly_stats` etc. — "events/measurements"). Facts hold IDs; you **join** to dims to get names. This is the same pattern Power BI models expect, so everything you learn here transfers directly to DAX/star-schema work.

## The queries (run in order — each teaches one concept)

### 1. SELECT + WHERE + ORDER BY — your first filter
```sql
select full_name, position, team, status
from fantasy.dim_player
where team = 'IND' and position = 'WR'
order by full_name;
```

### 2. COUNT — how big is the player universe?
```sql
select count(*) from fantasy.dim_player;
```

### 3. GROUP BY — players per position
```sql
select position, count(*) as players
from fantasy.dim_player
group by position
order by players desc;
```

### 4. Views — a saved query you treat like a table
```sql
select * from fantasy.v_manager_roster
where display_name = 'DrChino'
order by position, full_name;
```

### 5. JOIN — what the view does under the hood
```sql
select m.display_name, p.full_name, p.position, p.team
from fantasy.fact_roster r
join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
join fantasy.dim_player  p on p.player_id = r.player_id
where m.display_name = 'DrChino';
```
`fact_roster` only knows IDs. Each `join` swaps an ID for human-readable columns.

### 6. Multi-table GROUP BY — roster size per manager, per league
```sql
select l.name as league, l.season, m.display_name, count(*) as slots
from fantasy.fact_roster r
join fantasy.dim_league  l on l.league_id = r.league_id
join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
group by l.name, l.season, m.display_name
order by l.season desc, l.name, slots desc;
```

### 7. HAVING — filter *after* aggregating (RB hoarders)
```sql
select l.name as league, m.display_name, count(*) as rb_count
from fantasy.fact_roster r
join fantasy.dim_league  l on l.league_id = r.league_id
join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
join fantasy.dim_player  p on p.player_id = r.player_id
where p.position = 'RB' and l.season = 2026
group by l.name, m.display_name
having count(*) >= 5
order by rb_count desc;
```
`WHERE` filters rows before grouping; `HAVING` filters groups after.

### 8. NOT EXISTS — waiver-wire gold (active players rostered by nobody)
```sql
select p.full_name, p.position, p.team
from fantasy.dim_player p
where p.status = 'Active'
  and p.position in ('QB','RB','WR','TE')
  and p.team is not null
  and not exists (
    select 1
    from fantasy.fact_roster r
    join fantasy.dim_league l on l.league_id = r.league_id
    where r.player_id = p.player_id and l.season = 2026
  )
order by p.team, p.position;
```

### 9. Self-overlap — players you roster in BOTH leagues
```sql
select p.full_name, p.position, count(distinct r.league_id) as leagues
from fantasy.fact_roster r
join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
join fantasy.dim_league  l on l.league_id = r.league_id
join fantasy.dim_player  p on p.player_id = r.player_id
where m.display_name = 'DrChino' and l.season = 2026
group by p.full_name, p.position
having count(distinct r.league_id) = 2;
```

### 10. Year-over-year — who a manager kept (dynasty churn)
```sql
select p.full_name, p.position,
       max(l.season = 2025) filter_2025, -- postgres returns booleans; try it
       count(distinct l.season) as seasons_rostered
from fantasy.fact_roster r
join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
join fantasy.dim_league  l on l.league_id = r.league_id
join fantasy.dim_player  p on p.player_id = r.player_id
where m.display_name = 'DrChino' and l.name like 'Dynasty%'
group by p.full_name, p.position
order by seasons_rostered desc, p.full_name;
```
Players with `seasons_rostered = 2` survived your offseason; `1` = new or cut.

## Gotchas to remember

- **Both seasons are loaded.** 2025 and 2026 leagues have different `league_id`s. Join to `dim_league` and filter `l.season = 2026` when you want "now."
- **Sleeper IDs are text**, not numbers — always quote them.
- **Re-running the ingest is safe** (upserts). Refresh anytime: on the VM, re-run the Phase-1 block's last three commands.
- **`fact_roster.slot` is all `'bench'` for now** — starter/bench detection is a Phase-2 enhancement (Sleeper's `starters` array).

## Phase 2 queries (weekly stats + market values)

### 11. Your dynasty roster by real 2025 production
```sql
select p.full_name, p.position, round(sum(s.fantasy_pts),1) as ppr_2025
from fantasy.fact_roster r
join fantasy.dim_league  l on l.league_id = r.league_id and l.season = 2026
join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
join fantasy.dim_player  p on p.player_id = r.player_id
join fantasy.fact_weekly_stats s on s.player_id = r.player_id and s.season = 2025
where m.display_name = 'DrChino'
group by p.full_name, p.position
order by ppr_2025 desc;
```

### 12. Market value of every roster in your dynasty league (who's actually loaded?)
```sql
select m.display_name, sum(v.value) as roster_value
from fantasy.fact_roster r
join fantasy.dim_league  l on l.league_id = r.league_id and l.season = 2026 and l.name like 'Dynasty%'
join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
join fantasy.fact_trade_value v on v.player_id = r.player_id and v.format = 'dynasty'
group by m.display_name
order by roster_value desc;
```

### 13. Buy-low radar: falling market value but strong late-2025 usage
```sql
select p.full_name, p.position, v.value, v.trend_30d,
       round(avg(s.targets),1) as avg_targets_late25
from fantasy.fact_trade_value v
join fantasy.dim_player p on p.player_id = v.player_id
join fantasy.fact_weekly_stats s on s.player_id = v.player_id
     and s.season = 2025 and s.week >= 12
where v.format = 'dynasty' and v.trend_30d < 0 and p.position in ('WR','TE')
group by p.full_name, p.position, v.value, v.trend_30d
having avg(s.targets) >= 6
order by v.trend_30d;
```

## What's next (roadmap)

- **Phase 2:** first external feed (Vegas implied totals or projections) → `fact_vegas` / `fact_projection`
- **Phase 3:** edge views (buy-low, start/sit, waiver timing) + Power BI dashboard on top of this exact schema
- **Phase 4:** scheduled refresh + sanitized portfolio write-up
