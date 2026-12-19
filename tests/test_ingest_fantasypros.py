import ingest_fantasypros as fp


def test_norm_strips_punctuation_and_suffixes():
    assert fp.norm("Marvin Harrison Jr.") == "marvin harrison"
    assert fp.norm("Odell Beckham, Jr") == "odell beckham"
    assert fp.norm("D.K. Metcalf") == "dk metcalf"
    assert fp.norm("Kenneth Walker III") == "kenneth walker"
    assert fp.norm(None) == ""


def test_num():
    assert fp.num("3.5") == 3.5
    assert fp.num(7) == 7.0
    assert fp.num(None) is None
    assert fp.num("abc") is None


def test_rows_from_api_prefers_id_then_name_and_dedupes():
    fp_map = {"111": "S1"}
    name_map = {"jane doe": "S2"}
    players = [
        {"player_id": 111, "player_name": "Whoever", "rank_ecr": 5.0, "rank_min": 1, "rank_max": 9, "rank_std": 2.1},
        {"player_id": 999, "player_name": "Jane Doe", "rank_ecr": "10", "rank_min": None, "rank_max": 20},
        {"player_id": 111, "player_name": "Whoever", "rank_ecr": 99},  # duplicate sleeper id: first wins
        {"player_id": 555, "player_name": "Nobody", "rank_ecr": 1},  # no mapping
    ]
    rows = fp.rows_from_api(players, fp_map, name_map)
    assert sorted(rows) == [
        ("S1", "draft", 5, 1, 9, 2.1),
        ("S2", "draft", 10, None, 20, None),
    ]


def test_rows_from_csv_reads_newest_export(tmp_path, monkeypatch):
    monkeypatch.setattr(fp, "IMPORTS", str(tmp_path))
    assert fp.rows_from_csv({}, {}) is None  # no files at all
    (tmp_path / "ranks.csv").write_text(
        '\ufeff"RK","PLAYER NAME","BEST","WORST","STD DEV"\n'
        '"1","Jane Doe","1","4","0.9"\n'
        '"2","Unmapped Guy","1","6","1.1"\n',
        encoding="utf-8",
    )
    rows = fp.rows_from_csv({}, {"jane doe": "S2"})
    assert rows == [("S2", "draft", 1, 1, 4, 0.9)]


def test_api_key_prefers_environment(monkeypatch):
    monkeypatch.setenv("FANTASYPROS_API_KEY", "  abc  ")
    assert fp.api_key() == "abc"


def test_api_key_ignores_placeholder_in_secrets_file(tmp_path, monkeypatch):
    monkeypatch.delenv("FANTASYPROS_API_KEY", raising=False)
    secrets = tmp_path / "secrets.conf"
    secrets.write_text("OTHER=1\nFANTASYPROS_API_KEY=<paste key here>\n")
    monkeypatch.setattr(fp, "SECRETS", str(secrets))
    assert fp.api_key() is None
    secrets.write_text("FANTASYPROS_API_KEY=realkey\n")
    assert fp.api_key() == "realkey"


def test_api_key_missing_file_is_none(tmp_path, monkeypatch):
    monkeypatch.delenv("FANTASYPROS_API_KEY", raising=False)
    monkeypatch.setattr(fp, "SECRETS", str(tmp_path / "nope.conf"))
    assert fp.api_key() is None
