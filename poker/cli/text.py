"""v0.1 plain-text table UI: state rendering + player input parsing.

The rendering was replaced by Rich in v0.2; the input parser stays the same.
"""

from __future__ import annotations

from ..core.cards import cards_str
from ..core.engine import STREET_NAMES
from ..core.evaluator import hand_name


def show_hand_header(hand, hand_no: int) -> None:
    print("=" * 60)
    print(f"Hand {hand_no} | Blinds {hand.small_blind}/{hand.big_blind}")
    seats = []
    for i, p in enumerate(hand.players):
        mark = " [BTN]" if i == hand.button_pos else ""
        state = "out" if p.stack <= 0 else f"${p.stack}"
        seats.append(f"{i}:{p.name}{mark}({state})")
    print("Seats: " + "  ".join(seats))


def show_street(hand) -> None:
    board = cards_str(hand.board) if hand.board else "-"
    print(f"\n-- {STREET_NAMES[hand.street]} -- Board: {board} | Pot: ${hand.pot()}")


def show_action(hand, log_line: str) -> None:
    print(f"  {log_line}")


def show_hole_cards(hand, idx: int) -> None:
    p = hand.players[idx]
    print(f"Your hand: {cards_str(p.hole)}")


def show_showdown(hand, players) -> None:
    print("\n-- Showdown --")
    print(f"Board: {cards_str(hand.board)}")
    for p in players:
        if p.folded or not p.hole:
            continue
        if p.best_eval is None:
            label = "(others folded)"
        else:
            label = hand_name(p.best_eval)
        print(f"  {p.name}: {cards_str(p.hole)}  {label}  won ${p.won}")


def show_stacks(players) -> None:
    print("\nChips: " + "  ".join(f"{p.name} ${p.stack}" for p in players))


def parse_input(text: str, legal) -> tuple:
    """Parses player input into an Action. Raises ValueError on invalid input."""
    t = text.strip().lower()
    if not t:
        if legal.can_check:
            return ("check",)
        if legal.to_call > 0:
            return ("call",)
        raise ValueError("enter an action")
    if t in ("f", "fold"):
        return ("fold",)
    if t in ("c", "check"):
        if not legal.can_check:
            raise ValueError("cannot check (must call)")
        return ("check",)
    if t in ("call", "ca"):
        if legal.to_call <= 0:
            raise ValueError("nothing to call, check instead")
        return ("call",)
    if t in ("a", "allin", "all_in", "all-in"):
        return ("all_in",)
    if t in ("r", "raise"):
        if not legal.can_raise:
            raise ValueError("cannot raise")
        return ("raise_to", legal.min_raise_to)
    if t.startswith("r ") or t.startswith("raise "):
        if not legal.can_raise:
            raise ValueError("cannot raise")
        amount = int(t.split()[-1])
        if not (legal.min_raise_to <= amount <= legal.max_raise_to):
            raise ValueError(f"raise must be between {legal.min_raise_to}~{legal.max_raise_to}")
        return ("raise_to", amount)
    raise ValueError(f"cannot parse: {text!r}")


def human_decision(idx: int, legal, hand) -> tuple:
    """Gets the player's action interactively (retries on invalid input)."""
    p = hand.players[idx]
    from ..core.cards import cards_str

    while True:
        board = cards_str(hand.board) if hand.board else "-"
        print(f"    Board: {board} | Pot: ${hand.pot()} | Current bet: ${hand.current_bet}")
        prompt = f"  [{p.name}] Options: {legal.summary()}  > "
        try:
            text = input(prompt)
            if text.strip().lower() in ("q", "quit", "exit"):
                raise SystemExit(0)
            return parse_input(text, legal)
        except ValueError as e:
            print(f"    invalid input: {e}")
