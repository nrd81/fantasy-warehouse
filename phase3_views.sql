-- Phase 3: edge views — the analytics layer on top of the warehouse.

-- League power rankings: total market value of every roster
create or replace view fantasy.v_league_power as
select l.name as league, v.format, m.display_name,
       sum(v.value) as roster_value,
       rank() over (partition by l.league_id, v.format order by sum(v.value) desc) as rk
from fantasy.fact_roster r
join fantasy.dim_league  l on l.league_id = r.league_id and l.season = 2026
join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
join fantasy.fact_trade_value v on v.player_id = r.player_id
     and v.as_of = (select max(as_of) from fantasy.fact_trade_value)
group by l.league_id, l.name, v.format, m.display_name;

-- Market vs production: hype_gap > 0 = valued above what they produced (sell candidates);
-- hype_gap < 0 = produced more than the market credits (buy candidates)
create or replace view fantasy.v_market_vs_production as
with prod as (
  select player_id, round(sum(fantasy_pts),1) as ppr_2025,
         rank() over (order by sum(fantasy_pts) desc) as prod_rank
  from fantasy.fact_weekly_stats where season = 2025
  group by player_id
)
select p.player_id, p.full_name, p.position, p.team, v.format, v.value,
       v.overall_rank as market_rank, prod.ppr_2025, prod.prod_rank,
       prod.prod_rank - v.overall_rank as hype_gap
from fantasy.fact_trade_value v
join fantasy.dim_player p on p.player_id = v.player_id
join prod on prod.player_id = v.player_id
where v.as_of = (select max(as_of) from fantasy.fact_trade_value);

-- Waiver gold: players the market values that NOBODY in the league rosters
create or replace view fantasy.v_waiver_gold as
select l.name as league, v.format, p.full_name, p.position, p.team,
       v.value, v.overall_rank, v.trend_30d
from fantasy.dim_league l
join fantasy.fact_trade_value v
     on v.as_of = (select max(as_of) from fantasy.fact_trade_value)
join fantasy.dim_player p on p.player_id = v.player_id
where l.season = 2026
  and not exists (
    select 1 from fantasy.fact_roster r
    where r.league_id = l.league_id and r.player_id = v.player_id
  );

-- Trade radar: every OTHER manager's assets, priced vs production
create or replace view fantasy.v_trade_radar as
select l.name as league, m.display_name as owner, mv.*
from fantasy.fact_roster r
join fantasy.dim_league  l on l.league_id = r.league_id and l.season = 2026
join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
join fantasy.v_market_vs_production mv on mv.player_id = r.player_id
where m.display_name <> 'DrChino';
