"""`poker serve`: host a remote-play poker server (authoritative).

The server owns the engine and the chips. Remote players connect over TCP
(newline-delimited JSON, see poker.net) and send actions; the server runs the
game, broadcasts states, and can mix AI opponents into the empty seats.

Usage example (tailscale / LAN):
    poker serve --port 8080 --token secret --players 4 --ai 1
    # remote client: poker connect 100.64.0.1:8080 --token secret
"""

from __future__ import annotations

import argparse
import random
import socket
import time

from ..ai.bot import Bot
from ..core.engine import Hand, Player
from ..net import send_msg, state_from_hand, legal_to_dict
from ..core.cards import card_str

BROADCAST_PAUSE = 0.3  # seconds to let clients see each action


def _seat_label(seat: int) -> str:
    return f"Seat {seat}"


class Client:
    """One connected remote player."""

    def __init__(self, sock: socket.socket, seat: int, name: str) -> None:
        self.sock = sock
        self.file = sock.makefile("r", encoding="utf-8")
        self.seat = seat
        self.name = name
        self.alive = True


def serve(
    port: int = 8080,
    bind: str = "0.0.0.0",
    token: str | None = None,
    num_players: int = 2,
    ai_count: int = 0,
    small_blind: int = 1,
    big_blind: int = 2,
    starting_stack: int = 200,
    difficulty: str = "medium",
    seed: int | None = None,
) -> None:
    rng = random.Random(seed)
    if not (2 <= num_players <= 9):
        raise ValueError("players must be 2~9")
    if ai_count > num_players:
        raise ValueError("ai cannot exceed players")

    n_remote = num_players - ai_count
    ai_seats = set(range(ai_count))
    remote_seats = list(range(ai_count, num_players))

    print(f"poker serve on {bind}:{port}  (players={num_players}, ai={ai_count}, "
          f"remote={n_remote})")
    if token:
        print("token required for join")
    if seed is not None:
        print(f"seed = {seed}")

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((bind, port))
    server.listen(n_remote)

    clients: dict[int, Client] = {}  # seat -> client
    bots: dict[int, Bot] = {}

    # ---- accept remote players until the table is full ----
    print("waiting for remote players...")
    while len(clients) < n_remote:
        conn, addr = server.accept()
        try:
            msg = _recv_json(conn)
            if not msg or msg.get("type") != "join":
                send_msg(conn, {"type": "error", "message": "expected join"})
                conn.close()
                continue
            if token and msg.get("token") != token:
                send_msg(conn, {"type": "error", "message": "bad token"})
                conn.close()
                continue
            seat = remote_seats[len(clients)]
            client = Client(conn, seat, str(msg.get("name", f"P{seat}")))
            clients[seat] = client
            send_msg(conn, {"type": "welcome", "seat": seat,
                            "sb": small_blind, "bb": big_blind,
                            "stack": starting_stack})
            print(f"  {client.name} joined as seat {seat} "
                  f"({len(clients)}/{n_remote})")
        except (ConnectionError, OSError):
            conn.close()
    print("table full, dealing...")

    # ---- game loop (authoritative) ----
    players = [
        Player(f"AI{seat}" if seat in ai_seats else f"P{seat}", starting_stack,
               is_human=(seat not in ai_seats))
        for seat in range(num_players)
    ]
    for seat in ai_seats:
        bots[seat] = Bot(f"AI{seat}", difficulty=difficulty, rng=rng)

    hand_no = 0
    button = 0
    try:
        while sum(p.stack for p in players) > 0 and sum(1 for p in players if p.stack > 0) >= 2:
            hand_no += 1
            current_hand_no = hand_no

            def decision_fn(idx: int, legal, hand: Hand) -> tuple:
                if idx in bots:
                    return bots[idx].act(idx, legal, hand)
                client = clients[idx]
                if not client.alive:
                    return ("fold",)  # disconnected: auto-fold
                # announce whose turn it is, then ask that player
                announce = state_from_hand(hand, current_hand_no, hand.board)
                announce["acting"] = idx
                broadcast(announce, clients)
                state = state_from_hand(hand, current_hand_no, hand.board)
                state["acting"] = idx
                state["hole"] = [card_str(c) for c in hand.players[idx].hole]
                state["legal"] = legal_to_dict(legal)
                try:
                    send_msg(client.sock, state)
                    reply = _recv_json(client.sock)
                except (ConnectionError, OSError):
                    reply = None
                if not reply or reply.get("type") != "action":
                    client.alive = False
                    print(f"  {client.name} disconnected (auto-fold)")
                    return ("fold",)
                action = reply["action"]
                return (action[0], *action[1:])

            hand = Hand(
                players=players,
                small_blind=small_blind,
                big_blind=big_blind,
                button_pos=button,
                decision_fn=decision_fn,
                on_action=lambda idx, action, h: _on_action(
                    idx, action, h, current_hand_no, clients),
                rng=rng,
            )
            hand.play()
            _broadcast_result(hand, hand_no, clients)
            button = (button + 1) % num_players
            while players[button].stack <= 0:  # skip busted seats
                button = (button + 1) % num_players
    finally:
        for client in clients.values():
            try:
                client.sock.close()
            except OSError:
                pass
        server.close()

    winner = max(players, key=lambda p: p.stack)
    print(f"game over! winner: {winner.name} (${winner.stack})")


def _on_action(idx, action, hand, hand_no, clients) -> None:
    state = state_from_hand(hand, hand_no, hand.board)
    state["acting"] = idx
    broadcast(state, clients)
    time.sleep(BROADCAST_PAUSE)


def _broadcast_result(hand, hand_no, clients) -> None:
    showdown = any(p.best_eval is not None for p in hand.players)
    result = {
        "type": "result",
        "hand_no": hand_no,
        "showdown": showdown,
        "board": [card_str(c) for c in hand.board],
        "hands": [
            {"name": p.name, "hole": [card_str(c) for c in p.hole],
             "won": p.won}
            for p in hand.players
            if not p.folded and p.hole
        ],
        "chips": [{"name": p.name, "stack": p.stack} for p in hand.players],
    }
    broadcast(result, clients)
    time.sleep(1.0)


def broadcast(msg: dict, clients: dict[int, Client]) -> None:
    for client in list(clients.values()):
        if not client.alive:
            continue
        try:
            send_msg(client.sock, msg)
        except (ConnectionError, OSError):
            client.alive = False
            print(f"  {client.name} disconnected")


def _recv_json(sock: socket.socket) -> dict | None:
    try:
        return _read_line(sock)
    except (ConnectionError, OSError, ValueError):
        return None


def _read_line(sock: socket.socket) -> dict | None:
    import json

    buf = b""
    while b"\n" not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            return None
        buf += chunk
    line, _ = buf.split(b"\n", 1)
    try:
        return json.loads(line.decode("utf-8"))
    except json.JSONDecodeError:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="poker serve", description="remote-play server")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--token", default=None, help="join token (recommended)")
    parser.add_argument("--players", type=int, default=2, help="total players 2~9")
    parser.add_argument("--ai", type=int, default=0, help="AI seats among players")
    parser.add_argument("--sb", type=int, default=1)
    parser.add_argument("--bb", type=int, default=2)
    parser.add_argument("--stack", type=int, default=200)
    parser.add_argument("--difficulty", default="medium",
                        choices=["easy", "medium", "hard"])
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args(argv)
    serve(
        port=args.port, bind=args.bind, token=args.token,
        num_players=args.players, ai_count=args.ai,
        small_blind=args.sb, big_blind=args.bb, starting_stack=args.stack,
        difficulty=args.difficulty, seed=args.seed,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
