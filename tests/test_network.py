"""Network remote-play tests: server + simulated clients over TCP."""

import json
import socket
import threading
import time

from poker.commands.serve import serve


def _recv_line(file) -> dict | None:
    line = file.readline()
    return json.loads(line) if line else None


def _send(sock, obj):
    sock.sendall((json.dumps(obj) + "\n").encode("utf-8"))


def test_bad_token_rejected():
    port = 19001
    t = threading.Thread(
        target=serve,
        kwargs=dict(port=port, bind="127.0.0.1", token="sekret",
                    num_players=2, ai_count=1, starting_stack=30,
                    difficulty="easy", seed=3),
        daemon=True,
    )
    t.start()
    time.sleep(0.6)
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=5)
        _send(s, {"type": "join", "name": "bad", "token": "wrong"})
        s.settimeout(3)
        data = s.recv(4096)
        assert b'"error"' in data
        s.close()
    finally:
        pass


def test_remote_game_flow():
    port = 19002
    err: list[Exception] = []

    def run():
        try:
            serve(port=port, bind="127.0.0.1", token="sekret",
                  num_players=2, ai_count=1, small_blind=1, big_blind=2,
                  starting_stack=30, difficulty="easy", seed=3)
        except Exception as e:  # pragma: no cover
            err.append(e)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    time.sleep(0.6)

    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    f = s.makefile("r", encoding="utf-8")
    _send(s, {"type": "join", "name": "Remote", "token": "sekret"})

    welcome = _recv_line(f)
    assert welcome["type"] == "welcome"
    seat = welcome["seat"]

    states = 0
    actions = 0
    results = 0
    deadline = time.time() + 20
    try:
        while time.time() < deadline:
            msg = _recv_line(f)
            if msg is None:
                break
            mtype = msg["type"]
            if mtype == "state":
                states += 1
                if msg.get("legal"):
                    la = msg["legal"]
                    if la["can_check"]:
                        act = ["check"]
                    elif la["to_call"] > 0:
                        act = ["call"]
                    else:
                        act = ["fold"]
                    _send(s, {"type": "action", "action": act})
                    actions += 1
            elif mtype == "result":
                results += 1
                if results >= 3:
                    break
    finally:
        s.close()
    t.join(timeout=10)

    assert not err, f"server raised: {err}"
    assert states > 0 and actions > 0 and results >= 1
    assert seat in (0, 1)
