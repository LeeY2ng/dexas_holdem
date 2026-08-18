"""Network protocol for remote play (v2).

Newline-delimited JSON over TCP. The server is authoritative: it owns the
engine and the chips; clients only send actions and render states.

Messages:

C -> S:
    {"type": "join", "name": str, "token": str}
    {"type": "action", "action": [kind, ...]}   # e.g. ["raise_to", 60]

S -> C:
    {"type": "welcome", "seat": int, "sb": int, "bb": int, "stack": int}
    {"type": "error", "message": str}
    {"type": "state", "hand_no": int, "button": int, "street": int,
     "sb": int, "bb": int, "board": [str], "pot": int, "current_bet": int,
     "players": [{name, stack, street_bet, folded, all_in, is_human}],
     "hole": [str] | null,      # only the receiver's cards, only for them
     "acting": int | null,      # index of the player currently to act
     "legal": {...} | null,     # only when it is the receiver's turn
     "log": [str]}
    {"type": "result", "hand_no": int, "showdown": bool, "board": [str],
     "hands": [{name, hole, won}], "chips": [{name, stack}]}
"""

from __future__ import annotations

import json
import socket

from .core.cards import card_str


def send_msg(sock: socket.socket, obj: dict) -> None:
    """Sends one JSON message (newline terminated)."""
    sock.sendall((json.dumps(obj) + "\n").encode("utf-8"))


def recv_line(file) -> dict | None:
    """Reads one JSON message from a socket file; None on EOF/error."""
    line = file.readline()
    if not line:
        return None
    try:
        return json.loads(line)
    except json.JSONDecodeError:
        return None


def state_from_hand(hand, hand_no: int, board_codes: list[int]) -> dict:
    """Builds the shared part of a state message from a live Hand."""
    return {
        "type": "state",
        "hand_no": hand_no,
        "button": hand.button_pos,
        "street": hand.street,
        "sb": hand.small_blind,
        "bb": hand.big_blind,
        "board": [card_str(c) for c in hand.board],
        "pot": hand.pot(),
        "current_bet": hand.current_bet,
        "players": [
            {
                "name": p.name,
                "stack": p.stack,
                "street_bet": p.street_bet,
                "folded": p.folded,
                "all_in": p.all_in,
                "is_human": p.is_human,
            }
            for p in hand.players
        ],
        "acting": None,
        "hole": None,
        "legal": None,
        "log": list(hand.hand_log),
    }


def legal_to_dict(legal) -> dict:
    return {
        "to_call": legal.to_call,
        "can_check": legal.can_check,
        "can_fold": legal.can_fold,
        "can_raise": legal.can_raise,
        "min_raise_to": legal.min_raise_to,
        "max_raise_to": legal.max_raise_to,
        "all_in_amount": legal.all_in_amount,
    }


def dict_to_legal(legal: dict):
    """Builds a LegalActions from a legal dict (client side)."""
    from .core.engine import LegalActions

    la = LegalActions(to_call=legal["to_call"])
    la.can_check = legal["can_check"]
    la.can_fold = legal["can_fold"]
    la.can_raise = legal["can_raise"]
    la.min_raise_to = legal["min_raise_to"]
    la.max_raise_to = legal["max_raise_to"]
    la.all_in_amount = legal["all_in_amount"]
    return la
