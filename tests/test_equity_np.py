"""NumPy vectorized evaluator and Monte Carlo tests."""

import random

import numpy as np
import pytest

from poker.core.cards import parse_card
from poker.core.equity import monte_carlo
from poker.core.equity_np import eval_batch_np, monte_carlo_np
from poker.core.evaluator import evaluate
from poker.core.range import parse_hand_range


def encode_pure(cat: int, key: tuple) -> int:
    """Encodes a pure-Python evaluation into the same integer score as numpy."""
    k = list(key) + [0] * (5 - len(key))
    return (cat << 20) | (k[0] << 16) | (k[1] << 12) | (k[2] << 8) | (k[3] << 4) | k[4]


def test_eval_batch_matches_pure_python_exactly():
    """2000 random 7-card hands: numpy scores match the pure-Python evaluation exactly."""
    rng = np.random.default_rng(42)
    hands = np.array(
        [rng.choice(52, size=7, replace=False) for _ in range(2000)], dtype=np.int32
    )
    scores = eval_batch_np(hands)
    for i in range(hands.shape[0]):
        pure = evaluate(hands[i].tolist())
        assert scores[i] == encode_pure(*pure), f"hand {i} mismatch: {hands[i]}"


def test_eval_batch_known_hands():
    hands = np.array(
        [
            [parse_card(c) for c in "9s Ts Js Qs Ks 2c 3d".split()],  # straight flush
            [parse_card(c) for c in "2c 2d 2h 2s Kc 3d 4h".split()],  # four of a kind
            [parse_card(c) for c in "2c 2d 2h Ks Kd 3c 4h".split()],  # full house
            [parse_card(c) for c in "2h 5h 9h Jh Kh 3c 4d".split()],  # flush
            [parse_card(c) for c in "9c Td Js Qh Ks 2c 3d".split()],  # straight
            [parse_card(c) for c in "2c 2d 2h 9s Kc 3c 4h".split()],  # trips
            [parse_card(c) for c in "2c 2d 9h 9s Kc 3c 4h".split()],  # two pair
            [parse_card(c) for c in "2c 2d 9h Ts Kc 3c 4h".split()],  # one pair
            [parse_card(c) for c in "2c 5d 9h Ts Kc 3c 4h".split()],  # high card
        ],
        dtype=np.int32,
    )
    scores = eval_batch_np(hands)
    for i in range(len(scores) - 1):
        assert scores[i] > scores[i + 1], f"hands {i} and {i + 1} ordering wrong"


def test_monte_carlo_np_matches_pure():
    hero = [parse_card("As"), parse_card("Kd")]
    np_res = monte_carlo_np(hero, [None], n_sims=50_000, rng=np.random.default_rng(7))
    py_res = monte_carlo(hero, [None], n_sims=20_000, rng=random.Random(7))
    for key in ("win", "tie", "lose"):
        assert abs(np_res[key] - py_res[key]) < 0.02, f"{key}: np {np_res[key]:.3f} vs py {py_res[key]:.3f}"


def test_monte_carlo_np_reference():
    hero = [parse_card("As"), parse_card("Ac")]
    res = monte_carlo_np(hero, [None], n_sims=80_000, rng=np.random.default_rng(1))
    assert abs(res["win"] - 0.852) < 0.02


def test_monte_carlo_np_lock():
    hero = [parse_card("2c"), parse_card("2d")]
    board = [parse_card(s) for s in "2h 2s 9c Td 3s".split()]
    res = monte_carlo_np(hero, [None], board=board, n_sims=5_000)
    assert res["win"] == 1.0


def test_monte_carlo_np_exact_opp_dominated():
    hero = [parse_card("2c"), parse_card("7d")]
    opp = [parse_card("Ah"), parse_card("Ad")]
    board = [parse_card(s) for s in "Ac Kd 2h 9s 3d".split()]
    res = monte_carlo_np(hero, [opp], board=board, n_sims=2_000)
    assert res["lose"] == 1.0


def test_monte_carlo_with_range_opponent():
    """AA vs QQ range: win rate about 0.82 (pure-Python range path)."""
    hero = [parse_card("As"), parse_card("Ac")]
    qq = parse_hand_range("QQ")
    res = monte_carlo(hero, [qq], n_sims=10_000, rng=random.Random(3))
    assert abs(res["win"] - 0.82) < 0.03
    assert abs(sum(res.values()) - 1.0) < 1e-9


def test_monte_carlo_range_conflict_handling():
    """Ranges containing board cards: each sim only picks combos that don't conflict."""
    hero = [parse_card("As"), parse_card("Ac")]
    board = [parse_card(s) for s in "Qd 9c 3h".split()]
    qq = parse_hand_range("QQ")
    res = monte_carlo(hero, [qq], board=board, n_sims=5_000, rng=random.Random(4))
    assert abs(sum(res.values()) - 1.0) < 1e-9
    # Board has Qd: QQ is down to QcQs/QcQh/QsQh, opponent has trips Q, AA wins only by spiking an A
    assert 0.03 < res["win"] < 0.15


def test_multiway_range_sums():
    hero = [parse_card("As"), parse_card("Ks")]
    res = monte_carlo(
        hero,
        [parse_hand_range("QQ"), None],
        n_sims=5_000,
        rng=random.Random(5),
    )
    assert abs(sum(res.values()) - 1.0) < 1e-9
