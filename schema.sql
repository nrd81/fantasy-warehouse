--
-- PostgreSQL database dump
--

\restrict ZNObq247oz3HVnb3nYfQzVEdLF7HgSyqHFm7DSNZMeHJtMbWFOT9SrS82ohHifx

-- Dumped from database version 16.13
-- Dumped by pg_dump version 16.13

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: fantasy; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA fantasy;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: dim_game; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.dim_game (
    game_id text NOT NULL,
    season integer,
    week integer,
    gameday date,
    home_team text,
    away_team text,
    roof text,
    surface text,
    temp numeric,
    wind numeric
);


--
-- Name: dim_league; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.dim_league (
    league_id text NOT NULL,
    season integer,
    name text,
    total_rosters integer
);


--
-- Name: dim_manager; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.dim_manager (
    user_id text NOT NULL,
    league_id text NOT NULL,
    display_name text,
    team_name text
);


--
-- Name: dim_player; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.dim_player (
    player_id text NOT NULL,
    full_name text,
    "position" text,
    team text,
    status text,
    updated_at timestamp with time zone DEFAULT now()
);


--
-- Name: dim_stadium; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.dim_stadium (
    team text NOT NULL,
    stadium text,
    lat numeric,
    lon numeric,
    tz text,
    roof_type text
);


--
-- Name: etl_log; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.etl_log (
    run_at timestamp with time zone DEFAULT now(),
    step text,
    status text,
    detail text
);


--
-- Name: fact_draft_pick; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.fact_draft_pick (
    draft_id text NOT NULL,
    league_id text,
    season integer,
    round integer,
    pick_no integer NOT NULL,
    player_id text,
    user_id text
);


--
-- Name: fact_injury; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.fact_injury (
    player_id text NOT NULL,
    as_of date NOT NULL,
    status text,
    practice text
);


--
-- Name: fact_lineup; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.fact_lineup (
    league_id text NOT NULL,
    season integer,
    week integer NOT NULL,
    user_id text NOT NULL,
    player_id text NOT NULL,
    started boolean
);


--
-- Name: fact_matchup; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.fact_matchup (
    league_id text NOT NULL,
    season integer,
    week integer NOT NULL,
    user_id text NOT NULL,
    matchup_id integer,
    points numeric
);


--
-- Name: fact_pick_value; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.fact_pick_value (
    pick_name text NOT NULL,
    as_of date DEFAULT CURRENT_DATE NOT NULL,
    format text NOT NULL,
    value integer
);


--
-- Name: fact_projection; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.fact_projection (
    player_id text NOT NULL,
    season integer NOT NULL,
    week integer NOT NULL,
    source text NOT NULL,
    proj_pts numeric,
    floor numeric,
    ceiling numeric
);


--
-- Name: fact_roster; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.fact_roster (
    league_id text NOT NULL,
    user_id text NOT NULL,
    player_id text NOT NULL,
    slot text DEFAULT 'bench'::text
);


--
-- Name: fact_trade_value; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.fact_trade_value (
    player_id text NOT NULL,
    as_of date DEFAULT CURRENT_DATE NOT NULL,
    format text NOT NULL,
    value integer,
    overall_rank integer,
    position_rank integer,
    trend_30d integer
);


--
-- Name: fact_traded_pick; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.fact_traded_pick (
    league_id text NOT NULL,
    pick_season integer NOT NULL,
    round integer NOT NULL,
    original_user_id text NOT NULL,
    current_user_id text
);


--
-- Name: fact_transaction; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.fact_transaction (
    transaction_id text NOT NULL,
    league_id text,
    season integer,
    week integer,
    type text,
    status text,
    created_at timestamp with time zone,
    user_id text,
    player_id text NOT NULL,
    action text NOT NULL,
    waiver_bid integer
);


--
-- Name: fact_vegas; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.fact_vegas (
    team text NOT NULL,
    season integer NOT NULL,
    week integer NOT NULL,
    implied_total numeric,
    spread numeric
);


--
-- Name: fact_weekly_stats; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.fact_weekly_stats (
    player_id text NOT NULL,
    season integer NOT NULL,
    week integer NOT NULL,
    snaps numeric,
    targets numeric,
    air_yards numeric,
    fantasy_pts numeric,
    pass_yds numeric,
    rush_yds numeric,
    rec_yds numeric,
    team text,
    opponent text
);


--
-- Name: manager_signal; Type: TABLE; Schema: fantasy; Owner: -
--

CREATE TABLE fantasy.manager_signal (
    user_id text NOT NULL,
    league_id text NOT NULL,
    signal text NOT NULL,
    pct numeric,
    raw text,
    updated_at timestamp with time zone DEFAULT now()
);


--
-- Name: v_draft_roi; Type: VIEW; Schema: fantasy; Owner: -
--

CREATE VIEW fantasy.v_draft_roi AS
 SELECT d.season,
    d.league_id,
    d.round,
    d.pick_no,
    m.display_name,
    p.full_name,
    p."position",
    COALESCE(s.pts, (0)::numeric) AS draft_season_pts,
    v.value AS value_now
   FROM ((((fantasy.fact_draft_pick d
     JOIN fantasy.dim_player p ON ((p.player_id = d.player_id)))
     LEFT JOIN fantasy.dim_manager m ON (((m.user_id = d.user_id) AND (m.league_id = d.league_id))))
     LEFT JOIN LATERAL ( SELECT sum(ws.fantasy_pts) AS pts
           FROM fantasy.fact_weekly_stats ws
          WHERE ((ws.player_id = d.player_id) AND (ws.season = d.season))) s ON (true))
     LEFT JOIN ( SELECT fact_trade_value.player_id,
            fact_trade_value.value
           FROM fantasy.fact_trade_value
          WHERE ((fact_trade_value.format = 'dynasty'::text) AND (fact_trade_value.as_of = ( SELECT max(fact_trade_value_1.as_of) AS max
                   FROM fantasy.fact_trade_value fact_trade_value_1)))) v ON ((v.player_id = d.player_id)));


--
-- Name: v_league_power; Type: VIEW; Schema: fantasy; Owner: -
--

CREATE VIEW fantasy.v_league_power AS
 SELECT l.name AS league,
    v.format,
    m.display_name,
    sum(v.value) AS roster_value,
    rank() OVER (PARTITION BY l.league_id, v.format ORDER BY (sum(v.value)) DESC) AS rk
   FROM (((fantasy.fact_roster r
     JOIN fantasy.dim_league l ON (((l.league_id = r.league_id) AND (l.season = 2026))))
     JOIN fantasy.dim_manager m ON (((m.user_id = r.user_id) AND (m.league_id = r.league_id))))
     JOIN fantasy.fact_trade_value v ON (((v.player_id = r.player_id) AND (v.as_of = ( SELECT max(fact_trade_value.as_of) AS max
           FROM fantasy.fact_trade_value)))))
  GROUP BY l.league_id, l.name, v.format, m.display_name;


--
-- Name: v_lineup_efficiency; Type: VIEW; Schema: fantasy; Owner: -
--

CREATE VIEW fantasy.v_lineup_efficiency AS
 SELECT fl.league_id,
    fl.season,
    fl.week,
    fl.user_id,
    sum(ws.fantasy_pts) FILTER (WHERE fl.started) AS starter_pts,
    max(ws.fantasy_pts) FILTER (WHERE (NOT fl.started)) AS best_bench,
    min(ws.fantasy_pts) FILTER (WHERE fl.started) AS worst_starter,
    GREATEST((COALESCE(max(ws.fantasy_pts) FILTER (WHERE (NOT fl.started)), (0)::numeric) - COALESCE(min(ws.fantasy_pts) FILTER (WHERE fl.started), (0)::numeric)), (0)::numeric) AS swap_regret
   FROM (fantasy.fact_lineup fl
     LEFT JOIN fantasy.fact_weekly_stats ws ON (((ws.player_id = fl.player_id) AND (ws.season = fl.season) AND (ws.week = fl.week))))
  GROUP BY fl.league_id, fl.season, fl.week, fl.user_id;


--
-- Name: v_manager_intel; Type: VIEW; Schema: fantasy; Owner: -
--

CREATE VIEW fantasy.v_manager_intel AS
 SELECT l.name AS league,
    m.display_name,
    s.signal,
    s.pct,
    ((s.raw)::jsonb ->> 'verdict'::text) AS verdict,
    ((s.raw)::jsonb ->> 'raw_fmt'::text) AS detail,
    (((s.raw)::jsonb ->> 'z'::text))::numeric AS z,
    (((s.raw)::jsonb ->> 'n'::text))::numeric AS n,
    (((s.raw)::jsonb ->> 'low_n'::text) = 'true'::text) AS low_sample
   FROM ((fantasy.manager_signal s
     JOIN fantasy.dim_manager m ON (((m.user_id = s.user_id) AND (m.league_id = s.league_id))))
     JOIN fantasy.dim_league l ON ((l.league_id = s.league_id)))
  WHERE (((s.raw)::jsonb ->> 'src'::text) = 'ffcoach'::text);


--
-- Name: v_manager_profile; Type: VIEW; Schema: fantasy; Owner: -
--

CREATE VIEW fantasy.v_manager_profile AS
 SELECT l.name AS league,
    m.display_name,
    max(s.pct) FILTER (WHERE (s.signal = 'moves_per_season'::text)) AS moves_per_season,
    max(s.pct) FILTER (WHERE (s.signal = 'faab_per_season'::text)) AS faab_per_season,
    max(s.pct) FILTER (WHERE (s.signal = 'trades_total'::text)) AS trades_total,
    max(s.pct) FILTER (WHERE (s.signal = 'regret_drops'::text)) AS regret_drops
   FROM ((fantasy.manager_signal s
     JOIN fantasy.dim_manager m ON (((m.user_id = s.user_id) AND (m.league_id = s.league_id))))
     JOIN fantasy.dim_league l ON ((l.league_id = s.league_id)))
  GROUP BY l.name, m.display_name;


--
-- Name: v_manager_roster; Type: VIEW; Schema: fantasy; Owner: -
--

CREATE VIEW fantasy.v_manager_roster AS
 SELECT m.league_id,
    m.display_name,
    m.team_name,
    p.full_name,
    p."position",
    p.team
   FROM ((fantasy.fact_roster r
     JOIN fantasy.dim_manager m ON (((m.user_id = r.user_id) AND (m.league_id = r.league_id))))
     JOIN fantasy.dim_player p ON ((p.player_id = r.player_id)));


--
-- Name: v_market_vs_production; Type: VIEW; Schema: fantasy; Owner: -
--

CREATE VIEW fantasy.v_market_vs_production AS
 WITH prod AS (
         SELECT fact_weekly_stats.player_id,
            round(sum(fact_weekly_stats.fantasy_pts), 1) AS ppr_2025,
            rank() OVER (ORDER BY (sum(fact_weekly_stats.fantasy_pts)) DESC) AS prod_rank
           FROM fantasy.fact_weekly_stats
          WHERE (fact_weekly_stats.season = 2025)
          GROUP BY fact_weekly_stats.player_id
        )
 SELECT p.player_id,
    p.full_name,
    p."position",
    p.team,
    v.format,
    v.value,
    v.overall_rank AS market_rank,
    prod.ppr_2025,
    prod.prod_rank,
    (prod.prod_rank - v.overall_rank) AS hype_gap
   FROM ((fantasy.fact_trade_value v
     JOIN fantasy.dim_player p ON ((p.player_id = v.player_id)))
     JOIN prod ON ((prod.player_id = v.player_id)))
  WHERE (v.as_of = ( SELECT max(fact_trade_value.as_of) AS max
           FROM fantasy.fact_trade_value));


--
-- Name: v_player_venue; Type: VIEW; Schema: fantasy; Owner: -
--

CREATE VIEW fantasy.v_player_venue AS
 SELECT ws.player_id,
    p.full_name,
    p."position",
    ws.season,
    ws.week,
    ws.fantasy_pts,
    ws.team,
    ws.opponent,
        CASE
            WHEN (ws.team = g.home_team) THEN 'home'::text
            ELSE 'away'::text
        END AS site,
    g.roof,
    g.surface,
    g.temp,
    g.wind,
    g.home_team AS venue_team,
    st.stadium,
    st.lat,
    st.lon,
    st.tz
   FROM (((fantasy.fact_weekly_stats ws
     JOIN fantasy.dim_player p ON ((p.player_id = ws.player_id)))
     JOIN fantasy.dim_game g ON (((g.season = ws.season) AND (g.week = ws.week) AND ((g.home_team = ws.team) OR (g.away_team = ws.team)))))
     LEFT JOIN fantasy.dim_stadium st ON ((st.team = g.home_team)))
  WHERE (ws.team IS NOT NULL);


--
-- Name: v_trade_radar; Type: VIEW; Schema: fantasy; Owner: -
--

CREATE VIEW fantasy.v_trade_radar AS
 SELECT l.name AS league,
    m.display_name AS owner,
    mv.player_id,
    mv.full_name,
    mv."position",
    mv.team,
    mv.format,
    mv.value,
    mv.market_rank,
    mv.ppr_2025,
    mv.prod_rank,
    mv.hype_gap
   FROM (((fantasy.fact_roster r
     JOIN fantasy.dim_league l ON (((l.league_id = r.league_id) AND (l.season = 2026))))
     JOIN fantasy.dim_manager m ON (((m.user_id = r.user_id) AND (m.league_id = r.league_id))))
     JOIN fantasy.v_market_vs_production mv ON ((mv.player_id = r.player_id)))
  WHERE (m.display_name <> 'DrChino'::text);


--
-- Name: v_waiver_gold; Type: VIEW; Schema: fantasy; Owner: -
--

CREATE VIEW fantasy.v_waiver_gold AS
 SELECT l.name AS league,
    v.format,
    p.full_name,
    p."position",
    p.team,
    v.value,
    v.overall_rank,
    v.trend_30d
   FROM ((fantasy.dim_league l
     JOIN fantasy.fact_trade_value v ON ((v.as_of = ( SELECT max(fact_trade_value.as_of) AS max
           FROM fantasy.fact_trade_value))))
     JOIN fantasy.dim_player p ON ((p.player_id = v.player_id)))
  WHERE ((l.season = 2026) AND (NOT (EXISTS ( SELECT 1
           FROM fantasy.fact_roster r
          WHERE ((r.league_id = l.league_id) AND (r.player_id = v.player_id))))));


--
-- Name: dim_game dim_game_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.dim_game
    ADD CONSTRAINT dim_game_pkey PRIMARY KEY (game_id);


--
-- Name: dim_league dim_league_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.dim_league
    ADD CONSTRAINT dim_league_pkey PRIMARY KEY (league_id);


--
-- Name: dim_manager dim_manager_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.dim_manager
    ADD CONSTRAINT dim_manager_pkey PRIMARY KEY (user_id, league_id);


--
-- Name: dim_player dim_player_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.dim_player
    ADD CONSTRAINT dim_player_pkey PRIMARY KEY (player_id);


--
-- Name: dim_stadium dim_stadium_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.dim_stadium
    ADD CONSTRAINT dim_stadium_pkey PRIMARY KEY (team);


--
-- Name: fact_draft_pick fact_draft_pick_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.fact_draft_pick
    ADD CONSTRAINT fact_draft_pick_pkey PRIMARY KEY (draft_id, pick_no);


--
-- Name: fact_injury fact_injury_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.fact_injury
    ADD CONSTRAINT fact_injury_pkey PRIMARY KEY (player_id, as_of);


--
-- Name: fact_lineup fact_lineup_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.fact_lineup
    ADD CONSTRAINT fact_lineup_pkey PRIMARY KEY (league_id, week, user_id, player_id);


--
-- Name: fact_matchup fact_matchup_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.fact_matchup
    ADD CONSTRAINT fact_matchup_pkey PRIMARY KEY (league_id, week, user_id);


--
-- Name: fact_pick_value fact_pick_value_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.fact_pick_value
    ADD CONSTRAINT fact_pick_value_pkey PRIMARY KEY (pick_name, as_of, format);


--
-- Name: fact_projection fact_projection_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.fact_projection
    ADD CONSTRAINT fact_projection_pkey PRIMARY KEY (player_id, season, week, source);


--
-- Name: fact_roster fact_roster_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.fact_roster
    ADD CONSTRAINT fact_roster_pkey PRIMARY KEY (league_id, user_id, player_id);


--
-- Name: fact_trade_value fact_trade_value_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.fact_trade_value
    ADD CONSTRAINT fact_trade_value_pkey PRIMARY KEY (player_id, as_of, format);


--
-- Name: fact_traded_pick fact_traded_pick_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.fact_traded_pick
    ADD CONSTRAINT fact_traded_pick_pkey PRIMARY KEY (league_id, pick_season, round, original_user_id);


--
-- Name: fact_transaction fact_transaction_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.fact_transaction
    ADD CONSTRAINT fact_transaction_pkey PRIMARY KEY (transaction_id, player_id, action);


--
-- Name: fact_vegas fact_vegas_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.fact_vegas
    ADD CONSTRAINT fact_vegas_pkey PRIMARY KEY (team, season, week);


--
-- Name: fact_weekly_stats fact_weekly_stats_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.fact_weekly_stats
    ADD CONSTRAINT fact_weekly_stats_pkey PRIMARY KEY (player_id, season, week);


--
-- Name: manager_signal manager_signal_pkey; Type: CONSTRAINT; Schema: fantasy; Owner: -
--

ALTER TABLE ONLY fantasy.manager_signal
    ADD CONSTRAINT manager_signal_pkey PRIMARY KEY (user_id, league_id, signal);


--
-- PostgreSQL database dump complete
--

\unrestrict ZNObq247oz3HVnb3nYfQzVEdLF7HgSyqHFm7DSNZMeHJtMbWFOT9SrS82ohHifx

