-- Fantasy Football Data Warehouse — schema for postgres-central
-- Star-ish model. Run once: psql "$DATABASE_URL" -f schema.sql
create schema if not exists fantasy;

-- Dimensions
create table if not exists fantasy.dim_player (
  player_id  text primary key,
  full_name  text,
  position   text,
  team       text,
  status     text,
  updated_at timestamptz default now()
);

create table if not exists fantasy.dim_league (
  league_id     text primary key,
  season        int,
  name          text,
  total_rosters int
);

create table if not exists fantasy.dim_manager (
  user_id      text,
  league_id    text,
  display_name text,
  team_name    text,
  primary key (user_id, league_id)
);

-- Facts
create table if not exists fantasy.fact_roster (
  league_id text,
  user_id   text,
  player_id text,
  slot      text default 'bench',
  primary key (league_id, user_id, player_id)
);

create table if not exists fantasy.fact_weekly_stats (
  player_id    text,
  season       int,
  week         int,
  snaps        numeric,
  targets      numeric,
  air_yards    numeric,
  fantasy_pts  numeric,
  primary key (player_id, season, week)
);

create table if not exists fantasy.fact_projection (
  player_id text, season int, week int, source text,
  proj_pts numeric, floor numeric, ceiling numeric,
  primary key (player_id, season, week, source)
);

create table if not exists fantasy.fact_injury (
  player_id text, as_of date, status text, practice text,
  primary key (player_id, as_of)
);

create table if not exists fantasy.fact_vegas (
  team text, season int, week int, implied_total numeric, spread numeric,
  primary key (team, season, week)
);

-- Phase 2: market values (FantasyCalc snapshots; one row per player/day/format)
create table if not exists fantasy.fact_trade_value (
  player_id     text,
  as_of         date default current_date,
  format        text,
  value         int,
  overall_rank  int,
  position_rank int,
  trend_30d     int,
  primary key (player_id, as_of, format)
);

-- Bridge: FF Coach behavioral signals (already computed by the app; persisted here)
create table if not exists fantasy.manager_signal (
  user_id   text, league_id text, signal text,
  pct numeric, raw text, updated_at timestamptz default now(),
  primary key (user_id, league_id, signal)
);

-- Example "edge" view: buy-low targets — rising target share owned by exploitable managers
-- (fleshed out once fact_weekly_stats + manager_signal are populated)
create or replace view fantasy.v_manager_roster as
select m.league_id, m.display_name, m.team_name,
       p.full_name, p.position, p.team
from fantasy.fact_roster r
join fantasy.dim_manager m on m.user_id = r.user_id and m.league_id = r.league_id
join fantasy.dim_player  p on p.player_id = r.player_id;
