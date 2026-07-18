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
