"""Pure parsing logic in ingest_external: ID crosswalk and nflverse weekly stats."""
import ingest_external as ie

CROSSWALK = """gsis_id,sleeper_id,fantasypros_id,merge_name
00-0033873,4046,17298,Patrick Mahomes
00-0036389,,99999,No Sleeper Id
,1234,,No Gsis Id
NA,5678,NA,Dash Gsis
"""

STATS = """player_id,season_type,week,targets,receiving_air_yards,fantasy_points_ppr,passing_yards,rushing_yards,receiving_yards,recent_team,opponent_team
00-0033873,REG,1,0,NA,24.5,291,12,0,KC,BAL
00-0033873,REG,2,0,,18.0,250,5,0,KC,CIN
00-0033873,POST,3,0,,30.0,300,0,0,KC,BUF
00-0099999,REG,1,5,40,12.0,0,0,60,DAL,NYG
00-0033873,REG,NA,0,,1.0,0,0,0,KC,DEN
"""


def test_pick_skips_blank_and_na():
    row = {"a": "", "b": "NA", "c": None, "d": "x"}
    assert ie.pick(row, "a", "b", "c", "d") == "x"
    assert ie.pick(row, "a", "b", "c") is None
    assert ie.pick(row, "missing") is None


def test_parse_crosswalk_maps_gsis_to_sleeper():
    xw, idrows = ie.parse_crosswalk(CROSSWALK)
    # Only rows with BOTH ids make it into the gsis -> sleeper map.
    assert xw == {"00-0033873": "4046"}
    # dim_id_map keeps every row that has a sleeper id, with None for blanks / "NA".
    assert set(idrows) == {"4046", "1234", "5678"}
    assert idrows["4046"] == ("4046", "00-0033873", "17298", "Patrick Mahomes")
    assert idrows["1234"] == ("1234", None, None, "No Gsis Id")
    assert idrows["5678"][1] is None  # "NA" gsis id is treated as missing


def test_parse_stats_filters_and_maps():
    xw = {"00-0033873": "4046"}
    rows, unmatched = ie.parse_stats(STATS, xw, 2025)
    # POST-season row dropped; unknown gsis id counted; week "NA" dropped.
    assert set(rows) == {("4046", 2025, 1), ("4046", 2025, 2)}
    assert unmatched == 1
    wk1 = rows[("4046", 2025, 1)]
    # (player_id, season, week, snaps, targets, air_yards, fantasy_pts, pass, rush, rec, team, opp)
    assert wk1 == ("4046", 2025, 1, None, "0", None, "24.5", "291", "12", "0", "KC", "BAL")


def test_parse_stats_accepts_alternate_column_names():
    text = "player_id,week,air_yards,fantasy_points,team\n00-1,3,55,9.5,SEA\n"
    rows, _ = ie.parse_stats(text, {"00-1": "9"}, 2024)
    assert rows[("9", 2024, 3)][5:7] == ("55", "9.5")
    assert rows[("9", 2024, 3)][10] == "SEA"


def test_parse_stats_last_duplicate_week_wins():
    text = "player_id,week,fantasy_points_ppr\n00-1,1,5\n00-1,1,7\n"
    rows, _ = ie.parse_stats(text, {"00-1": "9"}, 2024)
    assert len(rows) == 1
    assert rows[("9", 2024, 1)][6] == "7"
