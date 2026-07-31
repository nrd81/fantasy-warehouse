-- ============================================================================
-- THE AUCTION ENGINE
-- For auction-draft leagues: real historical winning bids (via
-- ingest_auction.py -> fantasy.fact_auction), spending identities per manager,
-- scoring-true dollar values, a room-price curve learned from the league's own
-- bid history, and a measurements-only draft watchlist with hard max bids.
-- Requires schema.sql, phase3_views.sql, decision_views.sql, film_splits.sql.
-- Replace the hardcoded Sleeper user_id and league-name patterns with yours.
-- ============================================================================

-- Spending identity per manager from last season's auction, with ROI.
create or replace view fantasy.v_auction_profile as
with gm as (select league_id from fantasy.dim_league where season = 2026 and name not like 'Dynasty%' limit 1),
a as (
  select fa.*, dp.position, dp.full_name, coalesce(prod.ppr, 0) as ppr
  from fantasy.fact_auction fa
  join fantasy.dim_player dp on dp.player_id = fa.player_id
  left join (select player_id, round(sum(fantasy_pts)::numeric, 1) as ppr
             from fantasy.fact_weekly_stats where season = 2025 group by 1) prod
    on prod.player_id = fa.player_id
  where fa.season = 2025 and fa.amount is not null),
m as (
  select user_id, sum(amount) as spent, max(amount) as top_bid,
         count(*) filter (where amount >= 30) as big_buys,
         sum(amount) filter (where position = 'RB') as rb_d,
         sum(amount) filter (where position = 'WR') as wr_d,
         sum(amount) filter (where position = 'QB') as qb_d,
         sum(amount) filter (where position = 'TE') as te_d,
         sum(ppr) as total_ppr
  from a group by 1)
select dm.display_name, m.spent, m.top_bid, m.big_buys,
       m.rb_d, m.wr_d, m.qb_d, m.te_d,
       round(m.total_ppr / nullif(m.spent, 0), 1) as ppr_per_dollar
from m
join gm on true
join fantasy.dim_manager dm on dm.user_id = m.user_id and dm.league_id = gm.league_id;

-- Scoring-true $200 dollar values: market values position-adjusted by measured
-- league-true points-per-value-unit (fixes e.g. QB bias under 6pt passing TDs).
create or replace view fantasy.v_auction_values as
with latest as (select max(as_of) as d from fantasy.fact_trade_value),
v as (select player_id, value from fantasy.fact_trade_value, latest
      where as_of = latest.d and format = 'redraft'),
gm25 as (select league_id from fantasy.dim_league where season = 2025 and name not like 'Dynasty%' limit 1),
lt as (select fl.player_id, sum(fl.pts) as pts
       from fantasy.fact_lineup fl join gm25 on gm25.league_id = fl.league_id
       where fl.season = 2025 group by 1),
posf as (
  select dp.position, avg(lt.pts) / nullif(avg(v.value), 0) as ppd
  from v
  join fantasy.dim_player dp on dp.player_id = v.player_id
  join lt on lt.player_id = v.player_id
  where dp.position in ('QB','RB','WR','TE') and lt.pts > 50
  group by 1),
norm as (select avg(ppd) as base from posf),
adj0 as (
  select v.player_id, dp.position,
         v.value * coalesce(pf.ppd / nullif((select base from norm), 0), 1) as avalue
  from v
  join fantasy.dim_player dp on dp.player_id = v.player_id
  left join posf pf on pf.position = dp.position
  where dp.position in ('QB','RB','WR','TE')),
top as (select player_id, position, avalue, row_number() over (order by avalue desc) as rn from adj0),
repl as (select min(avalue) as rv from top where rn <= 200),
adj as (select t.player_id, t.position, greatest(t.avalue - repl.rv, 0) as excess
        from top t, repl where t.rn <= 200)
select a.player_id, dp.full_name, a.position,
       (1 + round(2184.0 * a.excess / nullif((select sum(excess) from adj), 0)))::int as dollar_value,
       db.ecr, db.expert_spread
from adj a
join fantasy.dim_player dp on dp.player_id = a.player_id
left join fantasy.v_draft_board db on db.player_id = a.player_id;

-- Room price curve: what THIS room historically pays for the Nth-best player
-- at each position, learned from multiple seasons of real auction amounts.
create or replace view fantasy.v_room_price as
with hist as (
  select fa.season, dp.position, fa.amount,
         row_number() over (partition by fa.season, dp.position order by fa.amount desc) as pos_rank
  from fantasy.fact_auction fa
  join fantasy.dim_player dp on dp.player_id = fa.player_id
  where fa.amount >= 1 and dp.position in ('QB','RB','WR','TE')),
curve as (select position, pos_rank, round(avg(amount), 0) as room_price
          from hist group by 1, 2),
now_rank as (select av.player_id, av.full_name, av.position, av.dollar_value, av.ecr,
                    row_number() over (partition by av.position order by av.dollar_value desc) as pos_rank
             from fantasy.v_auction_values av)
select n.player_id, n.full_name, n.position, n.pos_rank, n.dollar_value as my_value,
       c.room_price, n.dollar_value - coalesce(c.room_price, 1) as edge, n.ecr
from now_rank n
left join curve c on c.position = n.position and c.pos_rank = n.pos_rank;

-- The Watchlist: measurements only. Room discount + film percentile +
-- keeper-horizon age + expert conviction; honest flags ride as receipts.
create or replace view fantasy.v_my_targets as
with rp as (select * from fantasy.v_room_price where room_price is not null),
db as (select player_id, ppr_2025, volatility, best, worst from fantasy.v_draft_board),
film as (select player_id, epa_play, plays,
                percent_rank() over (partition by position order by epa_play) as epa_pctl
         from fantasy.v_player_epa where season = 2025 and plays >= 100),
bio as (select player_id, age from fantasy.v_player_bio),
env as (select a.player_id, max(a.ppg - b.ppg) as env_gap
        from fantasy.v_player_splits a
        join fantasy.v_player_splits b on b.player_id = a.player_id
         and b.dim = a.dim and b.bucket <> a.bucket
        where a.games >= 3 and b.games >= 3 and a.ppg > b.ppg and a.dim <> 'site'
        group by 1),
t as (
  select rp.player_id, rp.full_name, rp.position, rp.my_value, rp.room_price, rp.edge, rp.ecr,
         db.best, db.worst, coalesce(rp.ecr - db.best, 0) as ceiling_gap,
         db.ppr_2025, db.volatility, bio.age,
         round(100 * f.epa_pctl) as film_pctl, env.env_gap,
         round((1.6 * rp.edge
           + coalesce(20 * (f.epa_pctl - 0.5), 0)
           + case when bio.age <= 23 then 5 when bio.age <= 25 then 3
                  when bio.age >= 30 then -3 else 0 end
           + case when rp.ecr is not null and rp.ecr <= 60 then 3 else 0 end)::numeric, 1) as target_score
  from rp
  left join db on db.player_id = rp.player_id
  left join film f on f.player_id = rp.player_id
  left join bio on bio.player_id = rp.player_id
  left join env on env.player_id = rp.player_id
  where rp.my_value >= 5)
select t.*,
  case when coalesce(t.volatility, 1) <= 0.45 and coalesce(t.ppr_2025, 0) >= 180 then 'ANCHOR'
       when t.ceiling_gap >= 25 and coalesce(t.age, 99) <= 24 then 'LOTTERY'
       else 'VALUE' end as tier,
  t.my_value as max_bid,
  concat_ws(' · ',
    case when t.edge >= 5 then 'room discount $' || t.edge end,
    case when t.film_pctl >= 70 then 'film ' || t.film_pctl || 'th pctl EPA' end,
    case when t.age <= 25 then 'keeper age ' || t.age end,
    case when t.ceiling_gap >= 25 then 'expert ceiling #' || t.best end,
    case when t.env_gap >= 6 then 'ENV-SENSITIVE Δ' || round(t.env_gap, 1) end,
    case when coalesce(t.worst, 0) - coalesce(t.ecr, 0) >= 40 then 'experts split' end
  ) as receipts
from t;
