"""Range analysis (hero range) tests + AI 3-bet / c-bet behavior tests."""

import random

from poker.commands.odds import run_odds_range
from poker.core.cards import parse_card
from poker.core.engine import Hand, Player, LegalActions
from poker.ai.bot import Bot


def _stub_hand(idx: int = 0, street: int = 0):
    players = [Player("B", 200), Player("X", 200)]
    hand = Hand(players=players, deck=[])
    hand.street = street
    hand.players[idx].hole = []
    return hand, hand.players[idx]


def _legal(to_call=0, can_raise=True, stack=200, street_bet=0, current=0):
    la = LegalActions(to_call=to_call)
    la.can_check = to_call <= 0
    if can_raise:
        la.can_raise = True
        la.min_raise_to = current + 2
        la.max_raise_to = street_bet + stack
    return la


# ---------- hero range analysis ----------

def test_range_analysis_aa():
    res = run_odds_range("AA", ["random"], "", sims=20_000, verbose=False)
    assert abs(res["win"] - 0.85) < 0.03


def test_range_analysis_worst_hand():
    res = run_odds_range("72o", ["random"], "", sims=20_000, verbose=False)
    assert abs(res["win"] - 0.32) < 0.03


def test_range_analysis_sums_to_one():
    res = run_odds_range("QQ, 22-55", ["random"], "", sims=40_000, verbose=False)
    assert abs(sum(res.values()) - 1.0) < 1e-9
    # true aggregate win is ~0.595; give a wide margin for Monte Carlo noise
    assert 0.5 < res["win"] < 0.68


def test_range_analysis_best_worst_output(capsys):
    run_odds_range("AA, 72o", ["random"], "", sims=10_000, verbose=True)
    out = capsys.readouterr().out
    assert "Best combo" in out and "Worst combo" in out


# ---------- AI 3-bet ----------

def test_hard_bot_3bets_premium_facing_raise():
    bot = Bot("B", difficulty="hard", rng=random.Random(11))
    raises = 0
    for _ in range(150):
        hand, p0 = _stub_hand(street=0)
        p0.hole = [parse_card("As"), parse_card("Ac")]
        la = _legal(to_call=10, can_raise=True, stack=200, street_bet=2, current=12)
        action = bot.act(0, la, hand)
        if action[0] in ("raise_to", "all_in"):
            raises += 1
    assert raises / 150 > 0.8  # AA facing a raise almost always 3-bets


# ---------- AI continuation betting (c-bet) ----------

def test_hard_bot_cbets_strong_hand_on_flop():
    bot = Bot("B", difficulty="hard", rng=random.Random(13))
    bets = 0
    for _ in range(150):
        hand, p0 = _stub_hand(street=1)
        p0.hole = [parse_card("Ah"), parse_card("Kd")]
        hand.board = [parse_card(c) for c in "As 7c 2h".split()]  # top pair of aces
        la = _legal(to_call=0, can_raise=True, stack=200, street_bet=0, current=0)
        action = bot.act(0, la, hand)
        if action[0] in ("raise_to", "all_in"):
            bets += 1
    assert bets / 150 > 0.5  # strong hands continuation-bet on the flop


def test_bot_actions_still_legal_after_ai_upgrade():
    """Re-verifies action legality after the AI upgrade (regression guard)."""
    rng = random.Random(21)
    for difficulty in ("easy", "medium", "hard"):
        bot = Bot("B", difficulty=difficulty, rng=rng)
        for _ in range(100):
            hand, p0 = _stub_hand(street=rng.choice([0, 1]))
            hole = rng.sample(range(52), 2)
            p0.hole = hole
            if hand.street == 1:
                rest = [c for c in range(52) if c not in hole]
                hand.board = list(rng.sample(rest, 3))
            la = _legal(
                to_call=rng.choice([0, 2, 10]),
                can_raise=True,
                stack=200,
                street_bet=rng.choice([0, 2]),
                current=rng.choice([0, 4, 12]),
            )
            action = bot.act(0, la, hand)
            kind = action[0]
            assert kind in ("fold", "check", "call", "raise_to", "all_in")
            if kind == "raise_to":
                assert la.min_raise_to <= action[1] <= la.max_raise_to
