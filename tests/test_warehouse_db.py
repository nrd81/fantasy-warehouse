import warehouse_db


def test_dsn_prefers_database_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h:5432/d")
    assert warehouse_db.dsn() == "postgresql://u:p@h:5432/d"


def test_dsn_falls_back_to_password_file_and_quotes_it(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    pw = tmp_path / "pw"
    pw.write_text("p@ss/w:rd\n")
    monkeypatch.setattr(warehouse_db, "PASSWORD_FILE", str(pw))
    url = warehouse_db.dsn()
    assert url.startswith("postgresql://dingwall:p%40ss%2Fw%3Ard@127.0.0.1:5432/")
