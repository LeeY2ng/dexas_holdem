"""AI behavior tests: starting-hand tiers, style differences, action legality."""

import random

from poker.ai.bot import Bot, DIFFICULTIES, RandomBot, position_factor, preflop_tier
from poker.core.cards import parse_card
from poker.core.engine import Hand, IllegalAction, LegalActions, Player


def p(*cards: str) -> list[int]:
    return [parse_card(c) for c in cards]


# ---------- starting-hand tiers ----------

def test_preflop_tier():
    assert preflop_tier(*p("As", "Ac")) == 4        # AA
    assert preflop_tier(*p("Ks", "Kh")) == 4        # KK
    assert preflop_tier(*p("As", "Ks")) == 4        # AKs
    assert preflop_tier(*p("As", "Kd")) == 3        # AKo
    assert preflop_tier(*p("Ah", "Qh")) == 3        # AQs
    assert preflop_tier(*p("Ts", "Td")) == 3        # TT
    assert preflop_tier(*p("8h", "8d")) == 2        # 88
    assert preflop_tier(*p("7s", "8s")) == 1        # 87s suited connector
    assert preflop_tier(*p("2s", "7d")) == 0        # junk
    assert preflop_tier(*p("Qh", "Jh")) == 2        # QJs
    assert preflop_tier(*p("3s", "3d")) == 1        # 33 small pair


def _stub_hand(idx: int = 0, street: int = 0) -> tuple[Hand, Player]:
    """Builds a 2-player test stub (the engine requires at least 2 players)."""
    players = [Player("B", 200), Player("X", 200)]
    hand = Hand(players=players, deck=[])
    hand.street = street
    hand.players[idx].hole = []
    return hand, hand.players[idx]


# ---------- position factor ----------

def test_position_factor_follows_acting_order():
    players = [Player(f"P{i}", 200) for i in range(6)]
    hand = Hand(players=players, button_pos=4, deck=[])

    def factor(idx: int) -> float:
        return position_factor(idx, hand)

    assert factor(1) == 0.0   # UTG (first to act) is worst
    assert factor(4) == 0.6   # button (4th to act) is good
    assert factor(0) == 1.0   # BB acts last
    assert factor(4) > factor(1)


# ---------- action legality ----------

def _legal(to_call=0, can_raise=True, stack=200, street_bet=0, current=0):
    la = LegalActions(to_call=to_call)
    la.can_check = to_call <= 0
    if can_raise:
        la.can_raise = True
        la.min_raise_to = current + 2
        la.max_raise_to = street_bet + stack
    return la


def test_bot_actions_always_legal_across_states():
    """Property test: across many legal-state sets, the Bot only returns legal actions."""
    rng = random.Random(9)
    for difficulty in DIFFICULTIES:
        for _ in range(200):
            bot = Bot("B", difficulty=difficulty, rng=rng)
            hand, p0 = _stub_hand(street=rng.choice([0, 1, 2, 3]))
            p0.hole = rng.sample(range(52), 2)
            p0.street_bet = rng.choice([0, 0, 2, 5])
            current = p0.street_bet + rng.choice([0, 2, 10])
            to_call = max(0, current - p0.street_bet)
            la = _legal(
                to_call=to_call,
                can_raise=p0.street_bet + 200 > current,
                stack=200,
                street_bet=p0.street_bet,
                current=current,
            )
            action = bot.act(0, la, hand)
            kind = action[0]
            assert kind in ("fold", "check", "call", "raise_to", "all_in")
            if kind == "check":
                assert la.can_check
            if kind == "raise_to":
                assert la.can_raise
                assert la.min_raise_to <= action[1] <= la.max_raise_to


# ---------- difficulty differences ----------

def test_hard_bot_folds_less_to_raises():
    """Property: facing a raise, the easy AI folds medium hands more than the hard AI."""
    rng = random.Random(31)
    n_trials = 400
    medium_hands = [p("Kc", "Qd"), p("As", "Jd"), p("Jh", "Th"), p("9s", "9d")]

    def fold_share(difficulty: str) -> float:
        bot = Bot("B", difficulty=difficulty, rng=rng)
        folds = 0
        for _ in range(n_trials):
            cards = rng.choice(medium_hands)
            hand, p0 = _stub_hand(street=0)
            p0.hole = cards
            la = _legal(to_call=10, can_raise=True, stack=200, street_bet=2, current=12)
            action = bot.act(0, la, hand)
            if action[0] == "fold":
                folds += 1
        return folds / n_trials

    easy_fold = fold_share("easy")
    hard_fold = fold_share("hard")
    assert easy_fold > hard_fold, f"easy fold rate {easy_fold:.2f} should exceed hard {hard_fold:.2f}"
    assert easy_fold > 0.4, f"easy fold rate should be above 0.4, got {easy_fold:.2f}"
    assert hard_fold < 0.5, f"hard fold rate should be below 0.5, got {hard_fold:.2f}"


def test_hard_bot_raises_premium_hands():
    """The hard AI almost always raises premium hands (AA/KK/AKs)."""
    bot = Bot("B", difficulty="hard", rng=random.Random(5))
    raises = 0
    for _ in range(200):
        cards = random.Random().choice([p("As", "Ac"), p("Ks", "Kh"), p("As", "Ks")])
        hand, p0 = _stub_hand(street=0)
        p0.hole = cards
        la = _legal(to_call=0, can_raise=True, stack=200, street_bet=0, current=0)
        action = bot.act(0, la, hand)
        if action[0] in ("raise_to", "all_in"):
            raises += 1
    assert raises / 200 > 0.9


def test_random_bot_legal_actions():
    rng = random.Random(7)
    bot = RandomBot("R", rng=rng)
    for _ in range(100):
        hand, p0 = _stub_hand()
        p0.hole = rng.sample(range(52), 2)
        la = _legal(to_call=rng.choice([0, 2, 10]), can_raise=True)
        action = bot.act(0, la, hand)
        assert action[0] in ("fold", "check", "call", "raise_to")


def test_style_labels_present():
    assert DIFFICULTIES["easy"].label == "Easy"
    assert DIFFICULTIES["hard"].aggression > DIFFICULTIES["easy"].aggression
    assert DIFFICULTIES["hard"].equity_sims > DIFFICULTIES["easy"].equity_sims
