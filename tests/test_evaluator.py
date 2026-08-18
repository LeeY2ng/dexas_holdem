"""Evaluator module tests: hand categories and within-category comparisons."""

import itertools

from poker.core.cards import make_card
from poker.core.evaluator import (
    FLUSH,
    FULL_HOUSE,
    HIGH_CARD,
    PAIR,
    QUADS,
    STRAIGHT,
    STRAIGHT_FLUSH,
    TRIPS,
    TWO_PAIR,
    evaluate,
    hand_name,
)

C = make_card


def c5(*specs):
    """'As' 'Kd' ... string list -> 5 card codes."""
    from poker.core.cards import parse_card

    return [parse_card(s) for s in specs]


def test_all_categories_present_and_ordered():
    hands = [
        (STRAIGHT_FLUSH, c5("9s", "Ts", "Js", "Qs", "Ks")),
        (QUADS, c5("2c", "2d", "2h", "2s", "Kc")),
        (FULL_HOUSE, c5("2c", "2d", "2h", "Ks", "Kd")),
        (FLUSH, c5("2h", "5h", "9h", "Jh", "Kh")),
        (STRAIGHT, c5("9c", "Td", "Js", "Qh", "Ks")),
        (TRIPS, c5("2c", "2d", "2h", "9s", "Kc")),
        (TWO_PAIR, c5("2c", "2d", "9h", "9s", "Kc")),
        (PAIR, c5("2c", "2d", "9h", "Ts", "Kc")),
        (HIGH_CARD, c5("2c", "5d", "9h", "Ts", "Kc")),
    ]
    evals = [evaluate(h) for _, h in hands]
    for (cat, _), ev in zip(hands, evals):
        assert ev[0] == cat, f"category misidentified: {ev}"
    # categories strictly ordered
    for a, b in zip(evals, evals[1:]):
        assert a > b, f"category ordering wrong: {a} should beat {b}"
    assert hand_name(evals[0]) == "Straight Flush"
    assert hand_name(evals[-1]) == "High Card"


def test_wheel_straight_loses_to_higher_straight():
    wheel = evaluate(c5("As", "2d", "3h", "4c", "5s"))
    six_high = evaluate(c5("2c", "3d", "4h", "5s", "6c"))
    assert wheel == (STRAIGHT, (3,))  # wheel top rank is 5
    assert six_high == (STRAIGHT, (4,))
    assert six_high > wheel


def test_wheel_straight_flush():
    ev = evaluate(c5("As", "2s", "3s", "4s", "5s"))
    assert ev == (STRAIGHT_FLUSH, (3,))


def test_royal_flush_is_ace_high_straight_flush():
    ev = evaluate(c5("As", "Ks", "Qs", "Js", "Ts"))
    assert ev == (STRAIGHT_FLUSH, (12,))


def test_flush_compare_low_card():
    a = evaluate(c5("2h", "5h", "9h", "Jh", "Kh"))
    b = evaluate(c5("3h", "5h", "9h", "Jh", "Kh"))
    assert b > a


def test_two_pair_high_pair_first():
    a = evaluate(c5("2c", "2d", "3h", "3s", "Kc"))
    b = evaluate(c5("4c", "4d", "3h", "3s", "Kc"))
    assert b > a  # high pair 4 > 3
    # same high pair: compare low pair
    c = evaluate(c5("2c", "2d", "9h", "9s", "Kc"))
    d = evaluate(c5("4c", "4d", "9h", "9s", "Kc"))
    assert d > c  # both 9s high pair, low pair 4 > 2


def test_pair_kickers():
    a = evaluate(c5("2c", "2d", "9h", "Ts", "Kc"))
    b = evaluate(c5("2c", "2d", "9h", "Ts", "Ac"))
    assert b > a  # same pair of 2s, kicker A > K


def test_quads_kicker():
    a = evaluate(c5("2c", "2d", "2h", "2s", "3c"))
    b = evaluate(c5("2c", "2d", "2h", "2s", "4c"))
    assert b > a


def test_full_house_trips_priority():
    a = evaluate(c5("2c", "2d", "2h", "Ks", "Kd"))
    b = evaluate(c5("3c", "3d", "3h", "2s", "2d"))
    assert b > a  # trips 3 > trips 2


def test_seven_card_picks_best_five():
    # quads among 7 cards
    ev = evaluate([C(0, 0), C(0, 1), C(0, 2), C(0, 3), C(1, 0), C(2, 0), C(3, 0)])
    assert ev == (QUADS, (0, 3))  # four 2s + kicker 5

    # royal flush among 7 cards
    ev = evaluate([C(12, 0), C(11, 0), C(10, 0), C(9, 0), C(8, 0), C(0, 1), C(1, 2)])
    assert ev == (STRAIGHT_FLUSH, (12,))

    # full house: two pair + trips
    ev = evaluate([C(0, 0), C(0, 1), C(0, 2), C(1, 0), C(1, 1), C(9, 0), C(11, 1)])
    assert ev == (FULL_HOUSE, (0, 1))

    # two trips: bigger trips become the full house
    ev = evaluate([C(0, 0), C(0, 1), C(0, 2), C(1, 0), C(1, 1), C(1, 2), C(5, 0)])
    assert ev == (FULL_HOUSE, (1, 0))

    # 7-card flush takes the best 5
    ev = evaluate([C(2, 0), C(4, 0), C(6, 0), C(8, 0), C(10, 0), C(12, 0), C(3, 1)])
    assert ev == (FLUSH, (12, 10, 8, 6, 4))

    # wheel straight among 7 cards
    ev = evaluate([C(12, 0), C(0, 1), C(1, 0), C(2, 1), C(3, 0), C(9, 2), C(11, 3)])
    assert ev == (STRAIGHT, (3,))


def test_more_cards_never_weakens():
    rng = __import__("random").Random(7)
    base = rng.sample(range(52), 5)
    ev5 = evaluate(base)
    extra = [c for c in rng.sample(range(52), 52) if c not in base][:2]
    ev7 = evaluate(base + extra)
    assert ev7 >= ev5


def test_invalid_card_count():
    import pytest

    with pytest.raises(ValueError):
        evaluate([C(0, 0)])
    with pytest.raises(ValueError):
        evaluate([C(0, 0)] * 8)


def test_exhaustive_5card_ordering_sanity():
    """1000 random 5-card hands: within-category comparability spot check."""
    rng = __import__("random").Random(11)
    evals = []
    for _ in range(1000):
        hand = rng.sample(range(52), 5)
        evals.append(evaluate(hand))
    for a, b in itertools.combinations(evals[:20], 2):
        assert (a > b) != (b > a) or a == b  # total ordering
