-- Persist behavioral signals into fantasy.manager_signal (per manager, attached
-- to the CURRENT 2026 league so history rolls up across seasons by league name).
delete from fantasy.manager_signal
where signal in ('moves_per_season','faab_per_season','trades_total','regret_drops');

with cur as (
  select league_id, name from fantasy.dim_league where season = 2026
),
hist as (
  select f.*, l.name
  from fantasy.fact_transaction f
  join fantasy.dim_league l on l.league_id = f.league_id
  where f.user_id is not null
),
agg as (
  select h.user_id, c.league_id,
    round(count(distinct h.transaction_id)::numeric
          / greatest(count(distinct h.season),1), 1) as moves_per_season,
    round(coalesce(sum(h.waiver_bid),0)::numeric
          / greatest(count(distinct h.season),1), 0) as faab_per_season,
    count(distinct h.transaction_id) filter (where h.type = 'trade') as trades_total,
    count(*) filter (where h.action = 'drop' and exists (
      select 1 from fantasy.fact_trade_value v
      where v.player_id = h.player_id and v.format = 'dynasty' and v.value >= 2000
        and v.as_of = (select max(as_of) from fantasy.fact_trade_value)
    )) as regret_drops
  from hist h
  join cur c on c.name = h.name
  group by h.user_id, c.league_id
)
insert into fantasy.manager_signal (user_id, league_id, signal, pct, raw)
select user_id, league_id, s.signal, s.val, null
from agg,
lateral (values
  ('moves_per_season', moves_per_season),
  ('faab_per_season',  faab_per_season),
  ('trades_total',     trades_total::numeric),
  ('regret_drops',     regret_drops::numeric)
) as s(signal, val);

-- Readable profile view
create or replace view fantasy.v_manager_profile as
select l.name as league, m.display_name,
       max(s.pct) filter (where s.signal = 'moves_per_season') as moves_per_season,
       max(s.pct) filter (where s.signal = 'faab_per_season')  as faab_per_season,
       max(s.pct) filter (where s.signal = 'trades_total')     as trades_total,
       max(s.pct) filter (where s.signal = 'regret_drops')     as regret_drops
from fantasy.manager_signal s
join fantasy.dim_manager m on m.user_id = s.user_id and m.league_id = s.league_id
join fantasy.dim_league  l on l.league_id = s.league_id
group by l.name, m.display_name;

-- Lineup tilt: swap quality the week after a loss vs after a win (small n - raw holds counts)
create or replace view fantasy.v_manager_tilt as
with res as (
  select m.league_id, dl.name as league_name, dl.season, m.week,
         dm.display_name,
         case when m.points > o.points then 'W'
              when m.points < o.points then 'L' end as result
  from fantasy.fact_matchup m
  join fantasy.fact_matchup o
    on o.league_id = m.league_id and o.week = m.week
   and o.matchup_id = m.matchup_id and o.user_id <> m.user_id
  join fantasy.dim_league dl on dl.league_id = m.league_id
  join fantasy.dim_manager dm on dm.user_id = m.user_id and dm.league_id = m.league_id
),
joined as (
  select sd.display_name, sd.league, sd.events, sd.net, sd.hot_follow,
         r.result as prev_result
  from fantasy.v_swap_detail sd
  join res r
    on r.display_name = sd.display_name
   and sd.league in (r.league_name, r.league_id)
   and r.season = sd.season
   and r.week = sd.week - 1
  where r.result is not null
)
select display_name, league,
       sum(events) filter (where prev_result = 'L') as swaps_after_loss,
       round(sum(net) filter (where prev_result = 'L')
             / nullif(sum(events) filter (where prev_result = 'L'), 0), 2) as pps_after_loss,
       sum(events) filter (where prev_result = 'W') as swaps_after_win,
       round(sum(net) filter (where prev_result = 'W')
             / nullif(sum(events) filter (where prev_result = 'W'), 0), 2) as pps_after_win,
       round(coalesce(sum(net) filter (where prev_result = 'W')
             / nullif(sum(events) filter (where prev_result = 'W'), 0), 0)
           - coalesce(sum(net) filter (where prev_result = 'L')
             / nullif(sum(events) filter (where prev_result = 'L'), 0), 0), 2) as tilt_drop,
       round(100.0 * sum(hot_follow) filter (where prev_result = 'L')
             / nullif(sum(events) filter (where prev_result = 'L'), 0), 0) as hot_chase_after_loss_pct,
       round(100.0 * sum(hot_follow) filter (where prev_result = 'W')
             / nullif(sum(events) filter (where prev_result = 'W'), 0), 0) as hot_chase_after_win_pct
from joined
group by display_name, league;

delete from fantasy.manager_signal where signal in ('tilt_drop','hot_chase_after_loss');

insert into fantasy.manager_signal (user_id, league_id, signal, pct, raw)
select dm.user_id, cur.league_id, s.signal, s.val,
       '{"after_loss_swaps":'||coalesce(vt.swaps_after_loss,0)||',"after_win_swaps":'||coalesce(vt.swaps_after_win,0)||'}'
from fantasy.v_manager_tilt vt
join fantasy.dim_league cur on cur.season = 2026 and cur.name = vt.league
join fantasy.dim_manager dm on dm.league_id = cur.league_id and dm.display_name = vt.display_name
cross join lateral (values
  ('tilt_drop',            vt.tilt_drop),
  ('hot_chase_after_loss', vt.hot_chase_after_loss_pct)
) as s(signal, val)
where s.val is not null
on conflict (user_id, league_id, signal) do update set
  pct = excluded.pct, raw = excluded.raw, updated_at = now();
