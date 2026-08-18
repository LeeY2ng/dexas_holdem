"""Equity module tests: Monte Carlo win-rate sanity."""

import random

import pytest

from poker.core.cards import CardError, parse_card
from poker.core.equity import (
    REFERENCE_WINRATES,
    heads_up_preflop_winrate,
    monte_carlo,
)


def test_reference_preflop_winrates():
    rng = random.Random(1)
    for key, expected in REFERENCE_WINRATES.items():
        if key == "AKs":
            cards = [parse_card("As"), parse_card("Ks")]
        else:
            cards = [parse_card(key[0] + "s"), parse_card(key[1] + "h")]
        got = heads_up_preflop_winrate(cards, n_sims=8_000, rng=rng)
        assert abs(got - expected) < 0.02, f"{key}: expected ~{expected}, got {got:.3f}"


def test_win_tie_lose_sum_to_one():
    rng = random.Random(2)
    res = monte_carlo(
        [parse_card("As"), parse_card("Kd")], [None], n_sims=3_000, rng=rng
    )
    assert abs(res["win"] + res["tie"] + res["lose"] - 1.0) < 1e-9
    assert 0 <= res["win"] <= 1


def test_made_quads_on_river_is_lock():
    """Quads on the river is a lock (no opponent can have quads or a straight flush)."""
    rng = random.Random(3)
    res = monte_carlo(
        [parse_card("2c"), parse_card("2d")],
        [None],
        board=[parse_card(s) for s in "2h 2s 9c Td 3s".split()],
        n_sims=2_000,
        rng=rng,
    )
    assert res["win"] == 1.0


def test_exact_opponent_dominated():
    hero = [parse_card("2c"), parse_card("7d")]
    opp = [parse_card("Ah"), parse_card("Ad")]
    board = [parse_card(s) for s in "Ac Kd 2h 9s 3d".split()]
    res = monte_carlo(hero, [opp], board=board, n_sims=500)
    assert res["lose"] == 1.0


def test_known_board_flop_equity_range():
    """Flop draw scenario: the result should be in a sensible range (smoke test)."""
    rng = random.Random(4)
    res = monte_carlo(
        [parse_card("9h"), parse_card("8h")],
        [None],
        board=[parse_card(s) for s in "7h 6h 2c".split()],
        n_sims=4_000,
        rng=rng,
    )
    # open-ended straight draw + flush draw: win rate should be well above random
    assert res["win"] > 0.5


def test_multiway_sums_and_validation():
    rng = random.Random(5)
    res = monte_carlo(
        [parse_card("As"), parse_card("Ks")],
        [[parse_card("Qh"), parse_card("Qd")], None],
        n_sims=2_000,
        rng=rng,
    )
    assert abs(sum(res.values()) - 1.0) < 1e-9


def test_validation_errors():
    with pytest.raises(CardError):
        monte_carlo([parse_card("As")], [None])  # hero has only 1 card
    with pytest.raises(CardError):
        monte_carlo(
            [parse_card("As"), parse_card("As")], [None]
        )  # duplicate cards
    with pytest.raises(CardError):
        monte_carlo(
            [parse_card("As"), parse_card("Kd")],
            [None],
            board=[parse_card("2h")],  # 1-card board is invalid
        )
