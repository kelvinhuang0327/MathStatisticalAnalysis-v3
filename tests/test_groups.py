import pytest

from msa.groups import first_zone, is_valid, pack, pack_outcome, second_zone, unpack
from msa.periods import BOUNDARIES, SEALED, Phase, closes_at, following, phase


@pytest.mark.parametrize(
    ("category", "numbers", "second"),
    [
        ("B649", (1, 2, 3, 4, 5, 49), None),
        ("P638", (1, 2, 3, 4, 5, 38), 1),
        ("P638", (33, 34, 35, 36, 37, 38), 8),
        ("T539", (1, 2, 3, 4, 39), None),
    ],
)
def test_round_trip_ignores_number_order(
    category: str, numbers: tuple[int, ...], second: int | None
) -> None:
    value = pack(category, reversed(numbers), second)
    assert unpack(value) == (numbers, second)
    assert 0 < value < 2**63
    assert is_valid(category, value)


@pytest.mark.parametrize(
    ("category", "numbers", "second"),
    [
        ("B649", (1, 2, 3, 4, 5), None),
        ("B649", (1, 2, 3, 4, 5, 5), None),
        ("B649", (1, 2, 3, 4, 5, 6, 6), None),
        ("B649", (0, 1, 2, 3, 4, 5), None),
        ("B649", (1, 2, 3, 4, 5, 50), None),
        ("B649", (1, 2, 3, 4, 5, 6), 7),
        ("P638", (1, 2, 3, 4, 5, 39), 1),
        ("P638", (1, 2, 3, 4, 5, 6), None),
        ("P638", (1, 2, 3, 4, 5, 6), 9),
        ("T539", (1, 2, 3, 4, 40), None),
        ("T539", (1, 2, 3, 4, True), None),
    ],
)
def test_invalid_groups_are_refused(
    category: str, numbers: tuple[int, ...], second: int | None
) -> None:
    with pytest.raises(ValueError):
        pack(category, numbers, second)


def test_boolean_is_not_a_lottery_number() -> None:
    with pytest.raises(ValueError):
        pack("T539", (True, 2, 3, 4, 5))


def test_stored_values_are_checked_against_the_category() -> None:
    assert not is_valid("T539", pack("B649", [1, 2, 3, 4, 5, 6]))
    assert not is_valid("B649", pack("P638", [1, 2, 3, 4, 5, 6], 1))
    assert not is_valid("P638", pack("B649", [1, 2, 3, 4, 5, 6]))
    assert not is_valid("T539", 0)


def test_b649_outcome_keeps_the_extra_number() -> None:
    value = pack_outcome("B649", [1, 2, 3, 4, 5, 6], 49)
    assert (second_zone(value), first_zone(value)) == (49, 0b111111)
    with pytest.raises(ValueError, match="重複"):
        pack_outcome("B649", [1, 2, 3, 4, 5, 6], 6)


def test_every_boundary_belongs_to_the_right_phase() -> None:
    assert {Phase.HOLDOUT, Phase.GAP} == SEALED
    for category, (first, selection_end, holdout_end, gap_end) in BOUNDARIES.items():
        assert phase(category, first) is Phase.SELECTION
        assert phase(category, selection_end) is Phase.SELECTION
        assert phase(category, selection_end + 1) is Phase.HOLDOUT
        assert phase(category, holdout_end) is Phase.HOLDOUT
        assert phase(category, holdout_end + 1) is Phase.GAP
        assert phase(category, gap_end) is Phase.GAP
        assert phase(category, gap_end + 1) is Phase.AFTER
        with pytest.raises(ValueError):
            phase(category, first - 1)


@pytest.mark.parametrize(
    ("category", "period", "day", "expected"),
    [
        ("B649", 115000117, "2026-12-25", (115000118, "2026-12-29")),
        ("B649", 115000118, "2026-12-29", (116000001, "2027-01-01")),  # 跨年
        ("P638", 115000104, "2026-12-28", (115000105, "2026-12-31")),
        ("P638", 115000105, "2026-12-31", (116000001, "2027-01-04")),
        ("T539", 115000315, "2026-12-30", (115000316, "2026-12-31")),
        ("T539", 116000002, "2027-01-02", (116000003, "2027-01-04")),  # 星期日沒有
    ],
)
def test_the_following_period(
    category: str, period: int, day: str, expected: tuple[int, str]
) -> None:
    assert following(category, period, day) == expected


def test_the_cutoff_is_eight_in_the_evening_in_taiwan() -> None:
    assert closes_at("2027-01-01").isoformat() == "2027-01-01T20:00:00+08:00"
