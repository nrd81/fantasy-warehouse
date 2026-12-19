import ingest_games as ig

GAMES = """game_id,season,game_type,week,gameday,home_team,away_team,roof,surface,temp,wind
2024_01_KC_BAL,2024,REG,1,2024-09-05,BAL,KC,outdoors,grass,78,8
2024_02_X_Y,2024,REG,2,2024-09-12,Y,X,dome,fieldturf,NA,NA
2024_19_X_Y,2024,POST,19,2025-01-12,Y,X,outdoors,grass,40,5
2019_01_X_Y,2019,REG,1,2019-09-05,Y,X,outdoors,grass,70,3
bad_row,notanumber,REG,1,2024-09-05,A,B,,,,
"""


def test_clean_blanks_and_na():
    assert ig._clean({"k": "NA"}, "k") is None
    assert ig._clean({"k": ""}, "k") is None
    assert ig._clean({}, "k") is None
    assert ig._clean({"k": "12"}, "k") == "12"


def test_parse_games_filters_season_type_and_bad_rows():
    rows = ig.parse_games(GAMES, min_season=2022)
    assert [r[0] for r in rows] == ["2024_01_KC_BAL", "2024_02_X_Y"]


def test_parse_games_shape_and_nulls():
    rows = ig.parse_games(GAMES, min_season=2022)
    assert rows[0] == ("2024_01_KC_BAL", 2024, 1, "2024-09-05", "BAL", "KC", "outdoors", "grass", "78", "8")
    # "NA" temperature / wind become None so the numeric columns load as NULL.
    assert rows[1][8:] == (None, None)


def test_parse_games_min_season_boundary():
    assert len(ig.parse_games(GAMES, min_season=2019)) == 3
    assert ig.parse_games(GAMES, min_season=2030) == []
