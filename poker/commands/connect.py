"""`poker connect`: play remotely against a `poker serve` host.

Connects over TCP (newline-delimited JSON, see poker.net), reuses the local
table rendering (render.py) and the action menu (ActionMenu), and sends the
chosen action back to the authoritative server.

Usage:
    poker connect host:port --name Alice --token secret
"""

from __future__ import annotations

import argparse
import socket
import sys

from ..core.cards import card_str, parse_card
from ..core.engine import Player, Hand
from ..net import send_msg, recv_line, dict_to_legal

try:
    from rich.console import Console

    from ..cli.render import print_view

    RICH = True
except ImportError:  # pragma: no cover
    RICH = False


def _build_hand(state: dict) -> Hand:
    players = []
    for i, p in enumerate(state["players"]):
        pl = Player(p["name"], p["stack"], is_human=p["is_human"])
        pl.street_bet = p["street_bet"]
        pl.folded = p["folded"]
        pl.all_in = p["all_in"]
        players.append(pl)
    hand = Hand(players=players, small_blind=state["sb"], big_blind=state["bb"],
                button_pos=state["button"])
    hand.street = state["street"]
    hand.board = [parse_card(c) for c in state["board"]]
    hand.current_bet = state["current_bet"]
    hand.hand_log = list(state["log"])
    return hand


def connect(host: str, port: int, name: str, token: str | None = None) -> int:
    console = Console() if RICH else None
    emit = console.print if console else print

    sock = socket.create_connection((host, port), timeout=30)
    send_msg(sock, {"type": "join", "name": name, "token": token})
    file = sock.makefile("r", encoding="utf-8")

    msg = recv_line(file)
    if msg is None:
        print("connection closed by server")
        return 1
    if msg.get("type") == "error":
        print(f"server error: {msg.get('message')}")
        return 1
    if msg.get("type") != "welcome":
        print(f"unexpected message: {msg}")
        return 1

    seat = msg["seat"]
    emit(f"joined as seat {seat} (blinds {msg['sb']}/{msg['bb']}, "
         f"stack ${msg['stack']}) — waiting for the table to fill...")
    emit("keys: ← → select  Enter ok  Esc quit")

    my_hole: list[int] = []

    def render(state: dict, your_turn: bool = False) -> Hand:
        nonlocal my_hole
        hand = _build_hand(state)
        if state.get("hole"):
            my_hole = [parse_card(c) for c in state["hole"]]
        hand.players[seat].hole = list(my_hole)
        log = state["log"]
        action_text = "Your turn" if your_turn else (log[-1] if log else "Waiting...")
        if console is not None:
            console.clear()
            print_view(hand, state["hand_no"], console,
                       action_text=action_text, acting_idx=state.get("acting"))
        return hand

    try:
        while True:
            msg = recv_line(file)
            if msg is None:
                emit("server closed the connection")
                break
            mtype = msg.get("type")
            if mtype == "state":
                your_turn = msg.get("legal") is not None
                hand = render(msg, your_turn)
                if your_turn:
                    legal = dict_to_legal(msg["legal"])
                    if sys.stdin.isatty():
                        from ..cli.text import ActionMenu

                        def redraw() -> None:
                            if console is not None:
                                console.clear()
                                print_view(hand, msg["hand_no"], console,
                                           action_text="Your turn", acting_idx=seat)

                        action = ActionMenu(seat, legal, hand, hand.players[seat],
                                            redraw).run()
                    else:  # piped / tests: plain text input
                        from ..cli.text import parse_input

                        text = input(f"[{hand.players[seat].name}] Options: "
                                     f"{legal.summary()} > ")
                        action = parse_input(text, legal)
                    send_msg(sock, {"type": "action", "action": list(action)})
            elif mtype == "result":
                if console is not None:
                    console.clear()
                    if msg["showdown"]:
                        emit(f"Showdown: Board "
                             + (" ".join(msg["board"]) if msg["board"] else "-"))
                        for h in msg["hands"]:
                            emit(f"  {h['name']}: {' '.join(h['hole'])}  won ${h['won']}")
                    else:
                        emit("No showdown")
                    emit("Chips: " + ", ".join(
                        f"{c['name']} ${c['stack']}" for c in msg["chips"]))
            elif mtype == "error":
                emit(f"server error: {msg.get('message')}")
                break
            else:
                emit(f"unknown message: {mtype}")
    except (ConnectionError, OSError):
        emit("connection lost")
    finally:
        sock.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="poker connect",
                                     description="play remotely")
    parser.add_argument("host", help="server address (host or host:port)")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--name", default="Player")
    parser.add_argument("--token", default=None)
    args = parser.parse_args(argv)

    host = args.host
    if ":" in host and not host.startswith("["):  # host:port form
        host, _, port_s = host.rpartition(":")
        args.port = int(port_s)
    return connect(host, args.port, args.name, args.token)


if __name__ == "__main__":
    sys.exit(main())
