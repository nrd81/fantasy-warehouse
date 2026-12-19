import pytest

import ingest_ffcoach as fc

PAGE = r"""
<script>
const LEAGUES = [{id: 'L1', name: 'My "League" {x}'}, {id: 'L2'}];
const PROFILES = {a: {user_id: 1, signals: {s1: {pct: 50, note: 'a } b'}}}};
</script>
"""


def test_extract_block_handles_braces_inside_strings():
    leagues = fc.extract_block(PAGE, "LEAGUES")
    assert leagues.startswith("[") and leagues.endswith("]")
    assert "{x}" in leagues
    profiles = fc.extract_block(PAGE, "PROFILES")
    assert profiles.startswith("{") and profiles.endswith("}")
    assert "a } b" in profiles


def test_extract_block_output_parses_as_json5():
    json5 = pytest.importorskip("json5")
    data = json5.loads(fc.extract_block(PAGE, "LEAGUES"))
    assert data[0]["id"] == "L1" and data[1] == {"id": "L2"}
    prof = json5.loads(fc.extract_block(PAGE, "PROFILES"))
    assert prof["a"]["signals"]["s1"]["pct"] == 50


def test_extract_block_missing_name_exits():
    with pytest.raises(SystemExit):
        fc.extract_block(PAGE, "NOPE")


def test_extract_block_unbalanced_exits():
    with pytest.raises(SystemExit):
        fc.extract_block("const BROKEN = {a: 1", "BROKEN")


def test_norm():
    assert fc.norm("Real Deal: Grown-Man FFL") == "realdealgrownmanffl"
