-- ============================================================================
-- THE FILM ROOM + ENVIRONMENTAL SPLITS + BIO LAYER
-- Play-by-play EPA analytics, weather/venue splits, and immutable player bio,
-- bridged from nflverse's gsis-id world into Sleeper-id fantasy space via a
-- persisted DynastyProcess crosswalk (fantasy.dim_id_map, maintained by
-- ingest_external.py). Requires an nflverse load (players + play_by_play) in
-- schema `nfl`, plus schema.sql / phase3_views.sql applied.
-- ============================================================================

-- Bio: age, size, college, draft capital — immutable facts from a static load.
create or replace view fantasy.v_player_bio as
select d.player_id, d.full_name, d.position, d.team,
       nullif(n.birth_date, '')::date as birth_date,
       date_part('year', age(nullif(n.birth_date, '')::date))::int as age,
       n.height, n.weight, n.college_name, n.years_of_experience,
       n.draft_year::int as draft_year, n.draft_round::int as draft_round,
       n.draft_pick::int as draft_pick, n.draft_team, n.rookie_season,
       n.status as nfl_status
from fantasy.dim_player d
join fantasy.dim_id_map x on x.sleeper_id = d.player_id and x.gsis_id is not null
join nfl.players n on n.gsis_id = x.gsis_id;

-- Film: per player-season EPA aggregates with game-script splits.
-- Script Δ (epa_trailing - epa_leading) measures script independence.
create or replace view fantasy.v_player_epa as
with p as (
  select season, play_type, epa, cpoe, success, wp, air_yards, yardline_100,
         passer_player_id, rusher_player_id, receiver_player_id
  from nfl.play_by_play
  where play_type in ('pass','run') and epa is not null
),
roles as (
  select p.season, r.gsis, r.role, p.epa, p.success, p.wp, p.air_yards, p.yardline_100, p.cpoe
  from p, lateral (values (p.passer_player_id, 'pass'),
                          (p.rusher_player_id, 'rush'),
                          (p.receiver_player_id, 'target')) as r(gsis, role)
  where r.gsis is not null
),
agg as (
  select season, gsis,
    count(*) as plays,
    round(avg(epa)::numeric, 3) as epa_play,
    round(100.0 * avg(success::numeric), 1) as success_pct,
    round(avg(epa) filter (where wp < 0.4)::numeric, 3) as epa_trailing,
    round(avg(epa) filter (where wp > 0.6)::numeric, 3) as epa_leading,
    count(*) filter (where role = 'target') as targets,
    round(avg(air_yards) filter (where role = 'target')::numeric, 1) as adot,
    count(*) filter (where role = 'target' and yardline_100 <= 20) as rz_targets,
    count(*) filter (where role = 'target' and air_yards >= 20) as deep_targets,
    round(avg(cpoe) filter (where role = 'pass')::numeric, 2) as cpoe,
    count(*) filter (where role = 'pass') as dropbacks,
    count(*) filter (where role = 'rush') as rushes
  from roles group by 1, 2
)
select m.sleeper_id as player_id, dp.full_name, dp.position, a.season, a.plays,
       a.epa_play, a.success_pct, a.epa_trailing, a.epa_leading, a.targets, a.adot,
       a.rz_targets, a.deep_targets, a.cpoe, a.dropbacks, a.rushes
from agg a
join fantasy.dim_id_map m on m.gsis_id = a.gsis
join fantasy.dim_player dp on dp.player_id = m.sleeper_id
where a.plays >= 25;

-- Environmental splits: fantasy points per game by venue/surface/climate/wind/site.
create or replace view fantasy.v_player_splits as
with g as (
  select gm.season, gm.week, t.team, gm.roof, gm.surface, gm.temp, gm.wind,
         (t.team = gm.home_team) as at_home
  from fantasy.dim_game gm
  cross join lateral (values (gm.home_team), (gm.away_team)) as t(team)
),
ws as (select player_id, season, week, team, fantasy_pts
       from fantasy.fact_weekly_stats where fantasy_pts is not null and team is not null),
j as (select ws.player_id, ws.fantasy_pts,
             case when g.roof in ('dome','closed') then 'indoor' else 'outdoor' end as venue,
             case when g.surface ilike 'grass%' then 'grass' else 'turf' end as surf,
             case when g.temp is not null and g.temp <= 45 then 'cold'
                  when g.temp is not null then 'warm' end as climate,
             case when g.wind is not null and g.wind >= 15 then 'windy'
                  when g.wind is not null then 'calm' end as windb,
             case when g.at_home then 'home' else 'road' end as ha
      from ws join g on g.season = ws.season and g.week = ws.week and g.team = ws.team)
select player_id, d.dim, d.bucket, count(*) as games, round(avg(fantasy_pts)::numeric, 1) as ppg
from j, lateral (values ('venue', venue), ('surface', surf), ('climate', climate),
                        ('wind', windb), ('site', ha)) as d(dim, bucket)
where d.bucket is not null
group by player_id, d.dim, d.bucket;

-- Situational EPA splits: per player per season by downs, field position,
-- game script, and target depth — the film room's split-by-situation layer.
create or replace view fantasy.v_player_epa_splits as
with p as (
  select season, epa, wp, down, yardline_100, air_yards, play_type, qtr,
         roof, surface, temp, wind, posteam, home_team,
         passer_player_id, rusher_player_id, receiver_player_id
  from nfl.play_by_play
  where play_type in ('pass','run') and epa is not null and season >= 2024
),
roles as (
  select p.*, r.gsis, r.role
  from p, lateral (values (p.passer_player_id, 'pass'),
                          (p.rusher_player_id, 'rush'),
                          (p.receiver_player_id, 'target')) as r(gsis, role)
  where r.gsis is not null
),
j as (
  select season, gsis, epa,
    case when down in (1, 2) then 'early downs' when down in (3, 4) then 'late downs' end as downs,
    case when yardline_100 <= 20 then 'red zone' else 'open field' end as field,
    case when wp < 0.4 then 'trailing' when wp > 0.6 then 'leading' else 'neutral' end as script,
    case when role = 'target' and air_yards >= 15 then 'deep ball'
         when role = 'target' then 'short/mid' end as depth,
    case when roof in ('dome','closed') then 'indoor' when roof is not null then 'outdoor' end as venue,
    case when surface ilike 'grass%' then 'grass' when surface is not null then 'turf' end as surf,
    case when temp is not null and temp <= 45 then 'cold' when temp is not null then 'warm' end as climate,
    case when wind is not null and wind >= 15 then 'windy' when wind is not null then 'calm' end as windb,
    case when posteam = home_team then 'home' when posteam is not null then 'road' end as site,
    case when qtr <= 2 then '1st half' when qtr is not null then '2nd half' end as half
  from roles
)
select m.sleeper_id as player_id, j.season, d.dim, d.bucket,
       count(*) as plays, round(avg(j.epa)::numeric, 3) as epa
from j, lateral (values ('downs', j.downs), ('field', j.field), ('script', j.script),
                        ('depth', j.depth), ('venue', j.venue), ('surface', j.surf),
                        ('climate', j.climate), ('wind', j.windb), ('site', j.site),
                        ('half', j.half)) as d(dim, bucket)
join fantasy.dim_id_map m on m.gsis_id = j.gsis
where d.bucket is not null
group by 1, 2, 3, 4
having count(*) >= 8;

-- Outlier surfacer: valued players with the biggest environmental personality.
create or replace view fantasy.v_split_outliers as
with latest as (select max(as_of) as d from fantasy.fact_trade_value),
val as (select player_id, max(value) as value from fantasy.fact_trade_value, latest
        where as_of = latest.d group by player_id),
s as (select * from fantasy.v_player_splits where games >= 3)
select p.full_name, p.position, a.dim,
       a.bucket as hi_bucket, a.ppg as hi_ppg, a.games as hi_games,
       b.bucket as lo_bucket, b.ppg as lo_ppg, b.games as lo_games,
       a.ppg - b.ppg as gap, val.value
from s a
join s b on b.player_id = a.player_id and b.dim = a.dim and b.bucket <> a.bucket and a.ppg > b.ppg
join fantasy.dim_player p on p.player_id = a.player_id
join val on val.player_id = a.player_id and val.value >= 1500;
