"""Engine module tests: betting rounds, side pots, all-ins, settlement."""

import random

import pytest

from poker.ai.bot import RandomBot
from poker.core.cards import make_card, parse_card
from poker.core.engine import Hand, IllegalAction, Player, simulate_hand

C = make_card


def build_deck(hole_cards: dict[int, list[int]], board: list[int]) -> list[int]:
    """Builds an injected deck in seat order: 2 cards each + flop 3 + turn 1 + river 1."""
    n = max(hole_cards) + 1
    deck = []
    for i in range(n):
        deck.extend(hole_cards.get(i, []))
    deck.extend(board)
    assert len(deck) == 52 or len(set(deck)) == len(deck)  # no duplicates
    return deck


def make_players(stacks: list[int], names: list[str] | None = None) -> list[Player]:
    names = names or [f"P{i}" for i in range(len(stacks))]
    return [Player(name=n, stack=s) for n, s in zip(names, stacks)]


def run_hand(
    players: list[Player],
    decision_fn,
    deck: list[int],
    button: int = 0,
    sb: int = 1,
    bb: int = 2,
) -> Hand:
    hand = Hand(
        players=players,
        small_blind=sb,
        big_blind=bb,
        button_pos=button,
        decision_fn=decision_fn,
        deck=deck,
    )
    hand.play()
    return hand


# ---------- deck injection & basic flow ----------

def test_heads_up_blind_structure():
    players = make_players([100, 100])
    deck = build_deck({0: [parse_card("As"), parse_card("Kd")],
                       1: [parse_card("2c"), parse_card("2d")]},
                      [parse_card(s) for s in "3h 4d 5s 6c 9h".split()])
    hand = run_hand(players, lambda i, l, h: ("call",), deck)
    assert any("P0 SB 1" in line and "P1 BB 2" in line for line in hand.hand_log)


def test_bb_gets_option_to_check():
    players = make_players([100, 100])
    deck = build_deck({0: [parse_card("As"), parse_card("Kd")],
                       1: [parse_card("2c"), parse_card("2d")]},
                      [parse_card(s) for s in "3h 4d 5s 6c 9h".split()])

    def fn(i, legal, hand):
        if i == 0:
            return ("call",)      # SB limps
        return ("check",)         # BB takes the option to check

    hand = run_hand(players, fn, deck)
    assert "P1 checks" in hand.hand_log
    assert sum(p.stack for p in players) == 200


def test_bb_can_raise_after_limps():
    players = make_players([100, 100])
    deck = build_deck({0: [parse_card("As"), parse_card("Kd")],
                       1: [parse_card("2c"), parse_card("2d")]},
                      [parse_card(s) for s in "3h 4d 5s 6c 9h".split()])

    def fn(i, legal, hand):
        if i == 0:
            return ("call",)      # SB limps
        if legal.to_call == 0:
            return ("raise_to", 6)  # BB raises to 6
        return ("call",)

    hand = run_hand(players, fn, deck)
    assert "P1 raises to 6" in hand.hand_log
    assert sum(p.stack for p in players) == 200


def test_fold_to_bet_wins_without_showdown():
    players = make_players([100, 100])
    deck = build_deck({0: [parse_card("As"), parse_card("Kd")],
                       1: [parse_card("2c"), parse_card("2d")]},
                      [parse_card(s) for s in "3h 4d 5s 6c 9h".split()])

    def fn(i, legal, hand):
        if i == 0:
            return ("raise_to", 100)  # SB shoves
        return ("fold",)

    hand = run_hand(players, fn, deck)
    p0, p1 = players
    assert p0.won == 102 and p0.stack == 102
    assert p1.won == 0 and p1.stack == 98


# ---------- side pots ----------

def test_unequal_allin_side_pots():
    """A all-in 100, B/C all-in 60 each: main pot 180 contested 3-way, side pot 40 to A."""
    players = make_players([100, 60, 60], ["A", "B", "C"])
    deck = build_deck(
        {0: [parse_card("Ah"), parse_card("Kh")],
         1: [parse_card("2h"), parse_card("2d")],
         2: [parse_card("3c"), parse_card("4d")]},
        [parse_card(s) for s in "2s 2c 9c Kd Qh".split()],
    )

    def fn(i, legal, hand):
        return ("all_in",)

    run_hand(players, fn, deck, button=0)
    a, b, c = players
    assert a.won == 40          # side pot (only A covers 100)
    assert b.won == 180         # main pot: B's four 2s are best
    assert c.won == 0
    assert sum(p.stack for p in players) == 220  # chips conserved


def test_folded_player_dead_money_goes_to_pot():
    """C folds after posting the BB: its 2 chips are dead money in the main pot."""
    players = make_players([100, 60, 60], ["A", "B", "C"])
    deck = build_deck(
        {0: [parse_card("Ah"), parse_card("Kh")],
         1: [parse_card("2h"), parse_card("2d")],
         2: [parse_card("3c"), parse_card("4d")]},
        [parse_card(s) for s in "2s 2c 9c Kd Qh".split()],
    )

    def fn(i, legal, hand):
        if i == 0:
            return ("all_in",)
        if i == 1:
            return ("call",)   # B calls all-in
        return ("fold",)       # C folds (already posted the BB 2)

    run_hand(players, fn, deck, button=0)
    a, b, c = players
    assert a.won == 40          # side pot
    assert b.won == 122         # main pot 6 + 116 (incl. C's dead 2)
    assert c.won == 0
    assert sum(p.stack for p in players) == 220


def test_side_pot_split_on_tie():
    """A/B split the pot (same hand type and same kickers)."""
    players = make_players([100, 100], ["A", "B"])
    deck = build_deck(
        {0: [parse_card("As"), parse_card("Ac")],
         1: [parse_card("Ah"), parse_card("Ad")]},
        [parse_card(s) for s in "Kc Qd Js Th 9c".split()],
    )

    def fn(i, legal, hand):
        if i == 0:
            return ("all_in",)
        return ("call",)

    run_hand(players, fn, deck, button=0)
    a, b = players
    assert a.won == 100 and b.won == 100
    assert a.stack == 100 and b.stack == 100


def test_deep_side_pots_three_way_allin():
    """Three players all-in for different amounts: main pot + two side pots. A 200 / B 150 / C 50."""
    players = make_players([200, 150, 50], ["A", "B", "C"])
    # A strongest (straight flush), B next (four of a kind), C weakest
    deck = build_deck(
        {0: [parse_card("Ah"), parse_card("Kh")],
         1: [parse_card("2h"), parse_card("2d")],
         2: [parse_card("3c"), parse_card("4d")]},
        [parse_card(s) for s in "Qh Jh Th 2c 9d".split()],
    )

    def fn(i, legal, hand):
        return ("all_in",)

    run_hand(players, fn, deck, button=0)
    a, b, c = players
    # layers: 50 contested 3-way (150), 150 contested A/B (200), 200 to A (50)
    assert a.won == 150 + 200 + 50 == 400
    assert b.won == 0
    assert c.won == 0
    assert sum(p.stack for p in players) == 400


# ---------- illegal actions ----------

def test_check_when_bet_facing_raises():
    players = make_players([100, 100])
    deck = build_deck({0: [parse_card("As"), parse_card("Kd")],
                       1: [parse_card("2c"), parse_card("2d")]},
                      [parse_card(s) for s in "3h 4d 5s 6c 9h".split()])

    def fn(i, legal, hand):
        return ("check",)  # tries to check facing the BB bet

    with pytest.raises(IllegalAction):
        run_hand(players, fn, deck)


def test_raise_below_minimum_raises():
    players = make_players([100, 100])
    deck = build_deck({0: [parse_card("As"), parse_card("Kd")],
                       1: [parse_card("2c"), parse_card("2d")]},
                      [parse_card(s) for s in "3h 4d 5s 6c 9h".split()])

    def fn(i, legal, hand):
        if i == 0:
            return ("call",)
        return ("raise_to", 3)  # minimum raise is 4 (BB 2 -> 4)

    with pytest.raises(IllegalAction):
        run_hand(players, fn, deck)


# ---------- conservation & random games ----------

def test_chips_conserved_over_many_random_hands():
    rng = random.Random(123)
    stacks = [200, 200, 200]
    names = ["P0", "P1", "P2"]
    bots = [RandomBot(n, rng=random.Random(100 + i)) for i, n in enumerate(names)]
    total = sum(stacks)
    players = make_players(stacks, names)

    for _ in range(40):
        idx = 0
        # each bot stays at its fixed seat
        def fn(i, legal, hand, _bots=bots):
            return _bots[i].act(i, legal, hand)

        hand = Hand(
            players=players,
            small_blind=1,
            big_blind=2,
            button_pos=idx % 3,
            decision_fn=fn,
            rng=rng,
        )
        hand.play()
        assert sum(p.stack for p in players) == total, "chips not conserved"
        assert all(p.stack >= 0 for p in players)
        assert len(hand.board) == 5 or hand._hand_over()


def test_six_handed_random_game_conserves():
    rng = random.Random(777)
    stacks = [300] * 6
    names = [f"P{i}" for i in range(6)]
    bots = [RandomBot(n, rng=random.Random(50 + i)) for i, n in enumerate(names)]
    players = make_players(stacks, names)
    total = sum(stacks)

    for hand_no in range(15):
        def fn(i, legal, hand, _bots=bots):
            return _bots[i].act(i, legal, hand)

        hand = Hand(
            players=players,
            small_blind=5,
            big_blind=10,
            button_pos=hand_no % 6,
            decision_fn=fn,
            rng=rng,
        )
        hand.play()
        assert sum(p.stack for p in players) == total
        assert all(p.stack >= 0 for p in players)


def test_busted_player_auto_folds_next_hand():
    rng = random.Random(2024)
    stacks = [200, 200, 200]
    players = make_players(stacks, ["P0", "P1", "P2"])
    bots = [RandomBot(n, rng=random.Random(i)) for i, n in enumerate(["P0", "P1", "P2"])]
    total = sum(stacks)

    for hand_no in range(60):
        def fn(i, legal, hand, _bots=bots):
            return _bots[i].act(i, legal, hand)

        hand = Hand(
            players=players,
            small_blind=1,
            big_blind=2,
            button_pos=hand_no % 3,
            decision_fn=fn,
            rng=rng,
        )
        hand.play()
        assert sum(p.stack for p in players) == total
        busted = [p for p in players if p.stack == 0]
        for p in busted:
            assert p.folded  # busted players auto-fold


def test_blind_positions_skip_busted_seats():
    """Blinds are assigned among alive players only; busted seats are skipped."""
    # 3-handed, seat 1 busted: survivors A(btn? no, btn=2) C(btn) and A -> heads-up
    players = make_players([100, 0, 100], ["A", "B", "C"])
    hand = Hand(players=players, small_blind=1, big_blind=2, button_pos=2)
    assert hand.blind_positions() == (2, 0)  # C (button) is SB, A is BB

    # 4-handed, seat 1 busted, button=0: SB=seat2, BB=seat3
    players = make_players([100, 0, 100, 100], ["A", "B", "C", "D"])
    hand = Hand(players=players, small_blind=1, big_blind=2, button_pos=0)
    assert hand.blind_positions() == (2, 3)

    # 4-handed, BB seat (seat 2) busted: BB skips to the next alive seat
    players = make_players([100, 100, 0, 100], ["A", "B", "C", "D"])
    hand = Hand(players=players, small_blind=1, big_blind=2, button_pos=0)
    assert hand.blind_positions() == (1, 3)  # B is SB, C busted, D is BB


def test_three_handed_one_busts_goes_heads_up():
    """3-handed, one player busts: the two survivors play heads-up blinds."""
    players = make_players([100, 0, 100], ["A", "B", "C"])
    deck = build_deck(
        {0: [parse_card("As"), parse_card("Kd")],
         1: [parse_card("2c"), parse_card("2d")],
         2: [parse_card("Qh"), parse_card("Jh")]},
        [parse_card(s) for s in "3h 4d 5s 6c 9h".split()],
    )

    def fn(i, legal, hand):
        return ("call",)

    hand = run_hand(players, fn, deck, button=2)  # C is button
    # Heads-up: C (button) pays SB, A pays BB; B (busted) pays nothing
    assert any("C SB 1" in line and "A BB 2" in line for line in hand.hand_log)
    assert players[1].total_committed == 0
    assert sum(p.stack for p in players) == 200


def test_short_stack_blind_allin_handles():
    """A player all-in for less than the blind; the others keep playing normally."""
    players = make_players([1, 200, 200], ["A", "B", "C"])
    deck = build_deck(
        {0: [parse_card("2c"), parse_card("3d")],
         1: [parse_card("As"), parse_card("Ac")],
         2: [parse_card("Qh"), parse_card("Jh")]},
        [parse_card(s) for s in "9c 8d 7s 6h 2d".split()],
    )

    def fn(i, legal, hand):
        if i == 1 and legal.can_raise:
            return ("raise_to", legal.min_raise_to)
        if legal.to_call > 0:
            return ("call",)
        return ("check",)

    run_hand(players, fn, deck, button=1)  # A is at the BB seat with 1 chip -> all-in
    a, b, c = players
    assert a.stack == 0 and a.all_in          # A's short stack is all-in
    assert b.stack == 210                     # B wins the whole 19
    assert c.stack == 191
    assert sum(p.stack for p in players) == 401
