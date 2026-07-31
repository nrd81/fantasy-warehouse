"""Export warehouse edge views -> /fast/apps/ff-coach/data/intel.json (daily).
v2: every league-scoped section emits BOTH leagues with league-true values
(dynasty format for the Dynasty league, redraft for Grown Man keeper league).
"""
import datetime, json, urllib.parse
import psycopg2
import psycopg2.extras

PW = open("/home/nick/docker-apps/secrets/postgres_central_password").read().strip()
DSN = f"postgresql://dingwall:{urllib.parse.quote(PW, safe='')}@127.0.0.1:5432/dingwall_hub"
OUT = "/fast/apps/ff-coach/data/intel.json"

LEAGUE_TRUE = """((format = 'dynasty' and league like 'Dynasty%%')
                 or (format = 'redraft' and league not like 'Dynasty%%'))"""

QUERIES = {
    "league_power": f"""
        select league, display_name, roster_value, rk
        from fantasy.v_league_power where {LEAGUE_TRUE} order by league, rk""",
    "trade_targets": f"""
        select league, owner, full_name, position, value, hype_gap
        from fantasy.v_trade_radar where {LEAGUE_TRUE}
        order by hype_gap asc limit 40""",
    "trade_bait": f"""
        select league, owner, full_name, position, value, hype_gap
        from fantasy.v_trade_radar where {LEAGUE_TRUE}
        order by hype_gap desc limit 20""",
    "rival_intel": """
        select display_name, league, signal, verdict, detail, pct
        from fantasy.v_manager_intel where verdict in ('extreme','top quartile')
        order by display_name, pct desc""",
    "waiver_gold": f"""
        select league, full_name, position, team, value
        from fantasy.v_waiver_gold where {LEAGUE_TRUE}
        order by value desc limit 24""",
    "luck": """
        with m as (select * from fantasy.fact_matchup where season = 2025),
        ranked as (
          select league_id, week, user_id, points,
                 rank() over (partition by league_id, week order by points) - 1 as beaten,
                 count(*) over (partition by league_id, week) - 1 as opps from m),
        wins as (
          select m1.league_id, m1.user_id,
                 sum(case when m1.points > m2.points then 1 else 0 end) as actual_w
          from m m1 join m m2 on m2.league_id = m1.league_id and m2.week = m1.week
                   and m2.matchup_id = m1.matchup_id and m2.user_id <> m1.user_id
          group by m1.league_id, m1.user_id)
        select l.name as league, mgr.display_name, w.actual_w,
               round(sum(r.beaten::numeric / r.opps), 1) as expected_w,
               w.actual_w - round(sum(r.beaten::numeric / r.opps), 1) as luck
        from ranked r
        join wins w on w.user_id = r.user_id and w.league_id = r.league_id
        join fantasy.dim_manager mgr on mgr.user_id = r.user_id and mgr.league_id = r.league_id
        join fantasy.dim_league l on l.league_id = r.league_id
        group by l.name, mgr.display_name, w.actual_w order by l.name, luck desc""",
    "bench_regret": """
        select l.name as league, m.display_name, round(sum(e.swap_regret)::numeric, 1) as pts
        from fantasy.v_lineup_efficiency e
        join fantasy.dim_manager m on m.user_id = e.user_id and m.league_id = e.league_id
        join fantasy.dim_league l on l.league_id = e.league_id
        where e.season = 2025 group by l.name, m.display_name order by pts desc""",
    "arbitrage": """
        with board as (
          select full_name, position, ecr, expert_spread, redraft_value,
                 rank() over (order by redraft_value desc) as mkt_rank
          from fantasy.v_draft_board
          where ecr is not null and redraft_value is not null
        )
        select full_name, position, ecr, mkt_rank, (mkt_rank - ecr) as gap, expert_spread
        from board where ecr <= 120
        order by abs(mkt_rank - ecr) desc limit 14""",
    "tilt": """
        select display_name, league, tilt_drop, pps_after_loss, pps_after_win,
               hot_chase_after_loss_pct, swaps_after_loss, swaps_after_win
        from fantasy.v_manager_tilt
        where coalesce(swaps_after_loss, 0) + coalesce(swaps_after_win, 0) >= 8
        order by tilt_drop desc""",
    "buzz": """
        select p.full_name, b.kind, b.count
        from fantasy.fact_buzz b join fantasy.dim_player p on p.player_id = b.player_id
        where b.as_of = (select max(as_of) from fantasy.fact_buzz)
        order by b.count desc limit 12""",
    "verdicts": """
        select league, player_id, verdict, reason
        from fantasy.v_player_verdict where verdict <> 'WATCH'""",
    "packages": """
        select league, owner, get_player, get_value, give1, give1_value, give2, give2_value, overpay
        from (select vp.*, row_number() over (partition by league, get_player order by abs(overpay)) as rn
              from fantasy.v_trade_package vp) x
        where rn = 1""",
    "comps": """
        select format, player_id, comp_name, comp_value
        from (select c.*, row_number() over (partition by c.format, c.player_id
                                             order by abs(c.comp_value - c.value)) as rn
              from fantasy.v_player_comps c) x
        where rn <= 4""",
    "faab_burn": """
        select dm.display_name, coalesce(sum(t.waiver_bid), 0) as spent
        from fantasy.dim_manager dm
        join fantasy.dim_league dl on dl.league_id = dm.league_id
          and dl.season = 2026 and dl.name like 'Dynasty%%'
        left join fantasy.fact_transaction t on t.user_id = dm.user_id
          and t.league_id = dl.league_id and t.season = 2026 and t.type = 'waiver'
        group by 1 order by spent desc""",
    "my_targets": """
        select player_id, full_name, position, tier, my_value, max_bid, room_price,
               target_score, receipts
        from fantasy.v_my_targets order by target_score desc limit 25""",
    "auction_board": """
        select player_id, full_name, position, pos_rank, my_value, room_price, edge, ecr
        from fantasy.v_room_price order by my_value desc limit 200""",
    "auction_profiles": """
        select display_name, spent, top_bid, big_buys, rb_d, wr_d, qb_d, te_d, ppr_per_dollar
        from fantasy.v_auction_profile order by ppr_per_dollar desc""",
    "film": """
        select player_id, season, plays, epa_play, success_pct, epa_trailing, epa_leading,
               targets, adot, rz_targets, deep_targets, cpoe, dropbacks, rushes
        from fantasy.v_player_epa where season >= 2024""",
    "film_splits": """
        select player_id, dim, bucket, plays, epa
        from fantasy.v_player_epa_splits where season = 2025""",
    "splits": """
        select s.player_id, s.dim, s.bucket, s.games, s.ppg
        from fantasy.v_player_splits s
        join (select player_id from fantasy.fact_trade_value
              where as_of = (select max(as_of) from fantasy.fact_trade_value)
              group by player_id) v on v.player_id = s.player_id""",
    "split_outliers": """
        select full_name, position, dim, hi_bucket, hi_ppg, hi_games,
               lo_bucket, lo_ppg, lo_games, gap
        from fantasy.v_split_outliers
        order by gap desc limit 14""",
    "tendencies": """
        select display_name, round, position, picks, pct_of_round
        from fantasy.v_draft_tendencies where round <= 3
        order by display_name, round, pct_of_round desc""",
    "live_signals": """
        select league, user_id, display_name, signal, value, pct
        from fantasy.v_live_signals order by league, display_name, signal""",
    "triangles": """
        select league, team_b, team_c, i_send, v1, b_sends, v2, c_sends, v3,
               b_need_pct, c_need_pct, my_need_pct
        from fantasy.v_trade_triangle
        order by (b_need_pct + c_need_pct + my_need_pct), v1 desc limit 12""",
    "players": """
        with latest as (select max(as_of) as d from fantasy.fact_trade_value),
        vals as (
          select v.player_id,
                 max(v.value) filter (where v.format = 'dynasty') as value_dyn,
                 max(v.overall_rank) filter (where v.format = 'dynasty') as rank_dyn,
                 max(v.value) filter (where v.format = 'redraft') as value_rd
          from fantasy.fact_trade_value v, latest where v.as_of = latest.d
          group by v.player_id)
        select p.player_id, p.full_name, p.position, p.team,
               coalesce(vals.value_dyn, vals.value_rd) as value,
               vals.value_dyn, vals.value_rd,
               coalesce(prod.prod_rank - vals.rank_dyn, 0) as hype_gap,
               coalesce(prod.ppr, 0) as ppr_2025,
               own1.display_name as owner,
               own1.display_name as owner_dyn, own2.display_name as owner_gm,
               db.ecr, db.best, db.worst, db.expert_spread,
               bio.age, bio.height, bio.weight, bio.college_name,
               bio.draft_year, bio.draft_round,
               wk.weeks
        from vals
        join fantasy.dim_player p on p.player_id = vals.player_id
        left join (select player_id, round(sum(fantasy_pts)::numeric,1) as ppr,
                          rank() over (order by sum(fantasy_pts) desc) as prod_rank
                   from fantasy.fact_weekly_stats where season = 2025
                   group by player_id) prod on prod.player_id = vals.player_id
        left join (select r.player_id, m.display_name
                   from fantasy.fact_roster r
                   join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
                   join fantasy.dim_league l on l.league_id = r.league_id
                        and l.season = 2026 and l.name like 'Dynasty%%') own1
               on own1.player_id = vals.player_id
        left join (select r.player_id, m.display_name
                   from fantasy.fact_roster r
                   join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
                   join fantasy.dim_league l on l.league_id = r.league_id
                        and l.season = 2026 and l.name not like 'Dynasty%%') own2
               on own2.player_id = vals.player_id
        left join (select player_id, json_agg(fantasy_pts order by week) as weeks
                   from fantasy.fact_weekly_stats where season = 2025
                   group by player_id) wk on wk.player_id = vals.player_id
        left join fantasy.v_draft_board db on db.player_id = vals.player_id
        left join fantasy.v_player_bio bio on bio.player_id = vals.player_id
        order by coalesce(vals.value_dyn, vals.value_rd) desc""",
}


def main():
    conn = psycopg2.connect(DSN)
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    out = {"generated_at": datetime.datetime.now().isoformat(timespec="minutes")}
    for key, q in QUERIES.items():
        try:
            cur.execute(q)
            out[key] = [dict(r) for r in cur.fetchall()]
        except psycopg2.Error as e:
            conn.rollback()
            out[key] = []
            print(f"warn: section {key} skipped ({e})")
    with open(OUT, "w") as f:
        json.dump(out, f, default=str)
    print("intel.json written: " + ", ".join(f"{k}={len(v)}" for k, v in out.items() if isinstance(v, list)))
    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
