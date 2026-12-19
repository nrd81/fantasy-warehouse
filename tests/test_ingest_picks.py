import ingest_picks as ip

CURVE = {1: 10000, 2: 9000, 3: 8000, 5: 6000}  # rank 4 is missing on purpose

PICKS = """player,ecr_1qb
2026 Pick 1.01,1.2
2026 Pick 1.02,2
2026 Pick 1.04,4
2026 Pick 9.99,500
2026 Pick 0.00,0
Blank ECR,
Not Available,NA
,3
"""


def test_rank_is_rounded_and_looked_up():
    rows = dict((n, v) for n, _, v in ip.parse_pick_rows(PICKS, CURVE))
    assert rows["2026 Pick 1.01"] == 10000  # 1.2 -> rank 1
    assert rows["2026 Pick 1.02"] == 9000


def test_missing_rank_uses_nearest_rank():
    rows = dict((n, v) for n, _, v in ip.parse_pick_rows(PICKS, CURVE))
    # rank 4 has no entry; ranks 3 and 5 are equidistant and min() picks the first (3).
    assert rows["2026 Pick 1.04"] == 8000


def test_rank_is_clamped_to_curve_bounds():
    rows = dict((n, v) for n, _, v in ip.parse_pick_rows(PICKS, CURVE))
    assert rows["2026 Pick 9.99"] == 6000  # 500 -> max rank 5
    assert rows["2026 Pick 0.00"] == 10000  # 0 -> rank 1


def test_unusable_rows_are_skipped_and_format_is_dynasty():
    rows = ip.parse_pick_rows(PICKS, CURVE)
    names = [r[0] for r in rows]
    assert "Blank ECR" not in names and "Not Available" not in names
    assert len(rows) == 5
    assert {r[1] for r in rows} == {"dynasty"}
