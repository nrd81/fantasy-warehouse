-- ============================================================================
-- THE DECISION LAYER
-- Computed once in the warehouse; rendered everywhere (PWA modal, BI tooltip).
-- Verdicts, equal-value comps, 2-for-1 packages, positional needs, three-team
-- trade triangles, and a live 14-signal behavioral engine — all derived from
-- the star schema, all league-true (dynasty values for dynasty leagues,
-- redraft for keeper/redraft leagues), all recomputed on every refresh.
-- Requires: schema.sql + phase3_views.sql + compute_signals.sql applied first.
-- Note: replace the hardcoded Sleeper user_id with your own.
-- ============================================================================

-- Equal-value trade currency: every pair of players within ±7% market value.
create or replace view fantasy.v_player_comps as
with latest as (select max(as_of) as d from fantasy.fact_trade_value),
v as (select player_id, format, value from fantasy.fact_trade_value, latest where as_of = latest.d)
select a.format, a.player_id, pa.full_name, pa.position, a.value,
       pb.full_name as comp_name, pb.position as comp_pos, b.value as comp_value
from v a
join v b on b.format = a.format and b.player_id <> a.player_id
        and b.value between a.value * 0.93 and a.value * 1.07
join fantasy.dim_player pa on pa.player_id = a.player_id
join fantasy.dim_player pb on pb.player_id = b.player_id
where a.value >= 1000;

-- 2-for-1 package finder: my top 12 assets x every rival's top 3, best fits.
create or replace view fantasy.v_trade_package as
with latest as (select max(as_of) as d from fantasy.fact_trade_value),
val as (select player_id, format, value from fantasy.fact_trade_value, latest where as_of = latest.d),
lg as (select league_id, name, case when name like 'Dynasty%' then 'dynasty' else 'redraft' end as fmt
       from fantasy.dim_league where season = 2026),
roster as (
  select r.league_id, lg.name as league, r.user_id, m.display_name,
         p.full_name, p.position, val.value
  from fantasy.fact_roster r
  join lg on lg.league_id = r.league_id
  join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
  join fantasy.dim_player p on p.player_id = r.player_id
  join val on val.player_id = r.player_id and val.format = lg.fmt),
targets as (
  select * from (select roster.*, row_number() over (partition by league_id, user_id order by value desc) as rn
                 from roster where user_id <> '1059846736459411456') t
  where rn <= 3 and value >= 2500),
mine as (
  select * from (select roster.*, row_number() over (partition by league_id order by value desc) as rn
                 from roster where user_id = '1059846736459411456') t
  where rn <= 12)
select t.league, t.display_name as owner, t.full_name as get_player, t.value as get_value,
       a.full_name as give1, a.value as give1_value,
       b.full_name as give2, b.value as give2_value,
       a.value + b.value - t.value as overpay
from targets t
join mine a on a.league_id = t.league_id
join mine b on b.league_id = t.league_id and b.rn > a.rn
where (a.value + b.value) between t.value * 0.92 and t.value * 1.12
  and a.value < t.value and b.value < t.value;

-- The verdict engine: TARGET / AVOID / CLAIM / SELL HIGH / HOLD / FAIR / WATCH
-- per player per league, with a plain-English reason string.
create or replace view fantasy.v_player_verdict as
with latest as (select max(as_of) as d from fantasy.fact_trade_value),
lg as (select league_id, name, case when name like 'Dynasty%' then 'dynasty' else 'redraft' end as fmt
       from fantasy.dim_league where season = 2026),
val as (select v.player_id, v.format, v.value,
               rank() over (partition by v.format order by v.value desc) as mkt_rank
        from fantasy.fact_trade_value v, latest where v.as_of = latest.d),
prod as (select player_id, rank() over (order by sum(fantasy_pts) desc) as prod_rank
         from fantasy.fact_weekly_stats where season = 2025 group by player_id),
own as (select r.league_id, r.player_id, m.display_name, m.user_id
        from fantasy.fact_roster r
        join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id)
select lg.name as league, p.player_id, p.full_name, p.position, val.value,
       own.display_name as owner,
       coalesce(own.user_id = '1059846736459411456', false) as mine,
       coalesce(prod.prod_rank - val.mkt_rank, 0) as hype_gap,
       db.ecr, db.expert_spread,
       case
         when own.user_id = '1059846736459411456'
              and coalesce(prod.prod_rank - val.mkt_rank, 0) >= 15 then 'SELL HIGH'
         when own.user_id = '1059846736459411456' then 'HOLD'
         when own.player_id is null and val.value >= 1500 then 'CLAIM'
         when own.player_id is null then 'WATCH'
         when coalesce(prod.prod_rank - val.mkt_rank, 0) <= -12 then 'TARGET'
         when coalesce(prod.prod_rank - val.mkt_rank, 0) >= 20 then 'AVOID'
         else 'FAIR'
       end as verdict,
       concat_ws('; ',
         case when coalesce(prod.prod_rank - val.mkt_rank, 0) <= -12
              then 'outproduces price by ' || abs(prod.prod_rank - val.mkt_rank) || ' ranks' end,
         case when coalesce(prod.prod_rank - val.mkt_rank, 0) >= 20
              then 'priced ' || (prod.prod_rank - val.mkt_rank) || ' ranks above production' end,
         case when db.ecr is not null and db.ecr + 15 < val.mkt_rank
              then 'experts (' || db.ecr || ') like him more than the market (' || val.mkt_rank || ')' end,
         case when db.expert_spread >= 60 then 'experts split (spread ' || db.expert_spread || ')' end,
         case when own.display_name is not null and own.user_id <> '1059846736459411456'
              then 'owned by ' || own.display_name
              when own.display_name is null then 'free agent' end
       ) as reason
from lg
join val on val.format = lg.fmt
join fantasy.dim_player p on p.player_id = val.player_id
left join prod on prod.player_id = val.player_id
left join own on own.league_id = lg.league_id and own.player_id = val.player_id
left join fantasy.v_draft_board db on db.player_id = val.player_id;

-- Positional strength vs league average — the "need" input for multi-team trades.
create or replace view fantasy.v_position_need as
with latest as (select max(as_of) as d from fantasy.fact_trade_value),
lg as (select league_id, name, case when name like 'Dynasty%' then 'dynasty' else 'redraft' end as fmt
       from fantasy.dim_league where season = 2026),
roster as (
  select lg.name as league, r.user_id, m.display_name, p.position, v.value
  from fantasy.fact_roster r
  join lg on lg.league_id = r.league_id
  join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
  join fantasy.dim_player p on p.player_id = r.player_id
  join fantasy.fact_trade_value v on v.player_id = r.player_id and v.format = lg.fmt
   and v.as_of = (select d from latest)
  where p.position in ('QB','RB','WR','TE')),
ps as (select league, user_id, display_name, position, sum(value) as pos_value
       from roster group by league, user_id, display_name, position),
la as (select league, position, avg(pos_value) as avg_value from ps group by league, position)
select ps.league, ps.user_id, ps.display_name, ps.position, ps.pos_value,
       round(100.0 * ps.pos_value / nullif(la.avg_value, 0)) as pct_of_avg
from ps join la using (league, position);

-- Three-team trade triangles: value-balanced cycles where every team
-- receives at a position it measurably needs.
create or replace view fantasy.v_trade_triangle as
with latest as (select max(as_of) as d from fantasy.fact_trade_value),
lg as (select league_id, name, case when name like 'Dynasty%' then 'dynasty' else 'redraft' end as fmt
       from fantasy.dim_league where season = 2026),
roster as (
  select lg.name as league, r.user_id, m.display_name, p.full_name, p.position, v.value,
         row_number() over (partition by lg.name, r.user_id order by v.value desc) as rn
  from fantasy.fact_roster r
  join lg on lg.league_id = r.league_id
  join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
  join fantasy.dim_player p on p.player_id = r.player_id
  join fantasy.fact_trade_value v on v.player_id = r.player_id and v.format = lg.fmt
   and v.as_of = (select d from latest)
  where p.position in ('QB','RB','WR','TE')),
need as (select league, user_id, position, pct_of_avg from fantasy.v_position_need where pct_of_avg < 85),
me as (select * from roster where user_id = '1059846736459411456' and rn <= 8)
select a.league, b1.display_name as team_b, c1.display_name as team_c,
       a.full_name as i_send, a.value as v1, b1.full_name as b_sends, b1.value as v2,
       c1.full_name as c_sends, c1.value as v3,
       nb.pct_of_avg as b_need_pct, nc.pct_of_avg as c_need_pct, nm.pct_of_avg as my_need_pct
from me a
join roster b1 on b1.league = a.league and b1.user_id <> a.user_id and b1.rn <= 8
join roster c1 on c1.league = a.league and c1.user_id not in (a.user_id, b1.user_id) and c1.rn <= 8
join need nb on nb.league = a.league and nb.user_id = b1.user_id and nb.position = a.position
join need nc on nc.league = a.league and nc.user_id = c1.user_id and nc.position = b1.position
join need nm on nm.league = a.league and nm.user_id = a.user_id and nm.position = c1.position
where a.position <> b1.position and b1.position <> c1.position
  and abs(a.value - c1.value) <= a.value * 0.12
  and abs(b1.value - a.value) <= b1.value * 0.12
  and abs(c1.value - b1.value) <= c1.value * 0.12
  and a.value >= 1500;

-- The live behavioral engine: 14 signals per manager per league, computed
-- from the warehouse (transactions, lineups, matchups) and percentile-ranked
-- within each league. Refreshes with the pipeline instead of freezing in time.
create or replace view fantasy.v_live_signals as
with cur as (select league_id, name from fantasy.dim_league where season = 2026),
mgr as (select m.user_id, m.league_id, m.display_name, c.name as league
        from fantasy.dim_manager m join cur c on c.league_id = m.league_id),
hist as (select f.*, l.name as league from fantasy.fact_transaction f
         join fantasy.dim_league l on l.league_id = f.league_id
         where f.user_id is not null),
ms_rows as (
  select g.league, g.user_id, s.signal, s.pct as value
  from fantasy.manager_signal s
  join mgr g on g.user_id = s.user_id and g.league_id = s.league_id
  where s.signal in ('moves_per_season','faab_per_season','trades_total','regret_drops','tilt_drop','hot_chase_after_loss')),
faabv as (select h.league, h.user_id, 'faab_wk6'::text as signal,
                 round(100.0 * coalesce(sum(h.waiver_bid) filter (where h.week <= 6), 0)
                       / nullif(sum(h.waiver_bid), 0)) as value
          from hist h where h.waiver_bid > 0 group by 1, 2),
panic as (
  select d.league, d.user_id, 'panic_redrop'::text as signal,
         round(100.0 * count(*) filter (where exists (
             select 1 from hist a where a.action = 'add' and a.league_id = d.league_id
               and a.player_id = d.player_id and a.created_at > d.created_at
               and a.created_at <= d.created_at + interval '14 days'))
           / nullif(count(*), 0)) as value
  from (select * from hist where action = 'drop' and created_at is not null) d
  group by 1, 2),
zeros as (select l2.name as league, fl.user_id, 'zero_starts'::text as signal,
                 round(100.0 * count(*) filter (where fl.started and fl.pts = 0)
                       / nullif(count(*) filter (where fl.started), 0), 1) as value
          from fantasy.fact_lineup fl
          join fantasy.dim_league l2 on l2.league_id = fl.league_id
          group by 1, 2),
sw as (select sd.league as sleague, g.league, g.user_id,
              sum(sd.net) as net, sum(sd.events) as ev,
              sum(sd.hot_follow) as hf, sum(sd.hot_hit) as hh
       from fantasy.v_swap_detail sd
       join mgr g on g.display_name = sd.display_name
        and (sd.league = g.league or sd.league = g.league_id)
       group by 1, 2, 3),
sw_rows as (
  select league, user_id, s.signal, s.value from sw,
  lateral (values ('pts_per_swap', round(net / nullif(ev, 0), 2)),
                  ('hot_follow',   round(100.0 * hf / nullif(ev, 0))),
                  ('hot_hit',      round(100.0 * hh / nullif(hf, 0)))) as s(signal, value)),
br as (select l3.name as league, e.user_id, 'bench_regret'::text as signal,
              round(sum(e.swap_regret)::numeric, 1) as value
       from fantasy.v_lineup_efficiency e
       join fantasy.dim_league l3 on l3.league_id = e.league_id
       where e.season = 2025 group by 1, 2),
mm as (select * from fantasy.fact_matchup where season = 2025),
ranked as (select league_id, week, user_id,
                  rank() over (partition by league_id, week order by points) - 1 as beaten,
                  count(*) over (partition by league_id, week) - 1 as opps from mm),
wins as (select m1.league_id, m1.user_id,
                sum(case when m1.points > m2.points then 1 else 0 end) as actual_w
         from mm m1 join mm m2 on m2.league_id = m1.league_id and m2.week = m1.week
              and m2.matchup_id = m1.matchup_id and m2.user_id <> m1.user_id
         group by 1, 2),
lk as (select l4.name as league, r.user_id, 'luck'::text as signal,
              round(max(w.actual_w) - sum(r.beaten::numeric / r.opps), 1) as value
       from ranked r join wins w on w.user_id = r.user_id and w.league_id = r.league_id
       join fantasy.dim_league l4 on l4.league_id = r.league_id
       group by 1, 2),
allr as (
  select league, user_id, signal, value from ms_rows
  union all select league, user_id, signal, value from faabv
  union all select league, user_id, signal, value from panic
  union all select league, user_id, signal, value from zeros
  union all select league, user_id, signal, value from sw_rows
  union all select league, user_id, signal, value from br
  union all select league, user_id, signal, value from lk)
select g.league, g.user_id, g.display_name, a.signal, a.value,
       round(100 * percent_rank() over (partition by a.league, a.signal order by a.value)) as pct
from allr a
join mgr g on g.user_id = a.user_id and g.league = a.league
where a.value is not null;
