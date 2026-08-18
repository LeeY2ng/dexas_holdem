"""Range parser tests."""

import pytest

from poker.core.cards import parse_card
from poker.core.range import RangeError, parse_hand_range


def _count(spec: str) -> int:
    return len(parse_hand_range(spec).combos)


def test_pair_range_counts():
    assert _count("QQ") == 6
    assert _count("22") == 6
    assert _count("22-55") == 24   # 4 pairs x 6


def test_broadway_counts():
    assert _count("AKs") == 4
    assert _count("AKo") == 12
    assert _count("AK") == 16


def test_random_count():
    assert _count("random") == 1326
    assert _count("*") == 1326


def test_exact_cards():
    combos = parse_hand_range("AsKd").combos
    assert len(combos) == 1
    a, b = combos[0]
    assert sorted([a, b]) == sorted([parse_card("As"), parse_card("Kd")])


def test_mixed_spec():
    assert _count("AKs, QQ, 22-55") == 4 + 6 + 24


def test_comma_variants_and_case():
    assert _count("aks, qq") == 4 + 6
    assert _count("AKs，QQ") == 4 + 6  # Chinese comma also accepted


def test_no_duplicates_in_expansion():
    combos = parse_hand_range("AK").combos
    assert len(set(combos)) == len(combos)


def test_plus_notation():
    assert _count("QQ+") == 18          # QQ KK AA
    assert _count("22+") == 78          # 22..AA all pairs
    assert _count("AJs+") == 12         # AJs AQs AKs
    assert _count("ATo+") == 48         # ATo AJo AQo AKo
    assert _count("AT+") == 64          # AT..AK all (suited + offsuit)
    assert _count("76s+") == 4          # 76s only (low card rises to high-1)
    with pytest.raises(RangeError):
        parse_hand_range("QQ++")


def test_errors():
    for bad in ("", "XQ", "1Q", "QQ-", "-55", "A", "AKx", "QQ++"):
        with pytest.raises(RangeError):
            parse_hand_range(bad)


def test_descending_pair_range_rejected():
    with pytest.raises(RangeError):
        parse_hand_range("99-22")
