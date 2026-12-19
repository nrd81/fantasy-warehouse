import pytest

import draft_live


def test_snake_slot_first_round_forward():
    assert [draft_live.snake_slot(p, 12) for p in (1, 2, 12)] == [(1, 1), (1, 2), (1, 12)]


def test_snake_slot_second_round_reverses():
    assert [draft_live.snake_slot(p, 12) for p in (13, 14, 24)] == [(2, 12), (2, 11), (2, 1)]


def test_snake_slot_third_round_forward_again():
    assert draft_live.snake_slot(25, 12) == (3, 1)
    assert draft_live.snake_slot(36, 12) == (3, 12)


@pytest.mark.parametrize("teams", [8, 10, 12, 14])
def test_every_round_uses_each_slot_exactly_once(teams):
    for rnd in range(1, 6):
        slots = [draft_live.snake_slot((rnd - 1) * teams + i, teams)[1] for i in range(1, teams + 1)]
        assert sorted(slots) == list(range(1, teams + 1))


def test_main_requires_draft_id(monkeypatch):
    monkeypatch.setattr(draft_live, "DRAFT_ID", None)
    with pytest.raises(SystemExit):
        draft_live.main()
