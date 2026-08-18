"""Session recording and replay tests."""

import json

from poker.core.cards import parse_card
from poker.core.engine import Hand, Player
from poker.replay import (
    format_hand_record,
    load_session,
    make_hand_record,
    save_session,
)


def _deck_for(holes: dict[int, list[int]], board: list[str]) -> list[int]:
    n = max(holes) + 1
    deck = []
    for i in range(n):
        deck.extend(holes.get(i, []))
    deck.extend(parse_card(c) for c in board)
    return deck


def _run_scripted_hand() -> Hand:
    players = [
        Player("You", 100, is_human=True),
        Player("Alice", 100),
        Player("Bob", 100),
    ]
    deck = _deck_for(
        {0: [parse_card("As"), parse_card("Ac")],
         1: [parse_card("Kh"), parse_card("Kd")],
         2: [parse_card("2c"), parse_card("3d")]},
        ["9s", "8s", "7s", "6s", "5s"],
    )
    hand = Hand(players=players, small_blind=1, big_blind=2, button_pos=0, deck=deck)

    def fn(i, legal, h):
        if i == 0 and legal.can_raise:
            return ("raise_to", min(40, legal.max_raise_to))
        if i == 1 and legal.to_call > 0:
            return ("call",)
        if i == 1:
            return ("check",)
        return ("fold",)

    hand.decision_fn = fn
    hand.play()
    return hand


def test_engine_events_structure():
    hand = _run_scripted_hand()
    types = [e["type"] for e in hand.events]
    assert types[0] == "deal"
    assert "street" in types and "action" in types and "result" in types
    # event order: deal -> street(preflop) -> actions -> street(flop) -> ... -> result
    assert types.index("street") < types.index("result")
    deal = hand.events[0]
    assert set(deal["holes"]) == {0, 1, 2}
    assert len(deal["holes"][0]) == 2
    result = hand.events[-1]
    assert result["type"] == "result"
    assert result["showdown"] is True
    assert result["winners"]  # someone won chips


def test_record_save_load_roundtrip(tmp_path):
    hand = _run_scripted_hand()
    rec = make_hand_record(
        1, 0, hand.small_blind, hand.big_blind,
        [type("P", (), {"name": p.name, "is_human": p.is_human, "stack_before": 100})()
         for p in hand.players],
        hand.events,
    )
    path = tmp_path / "sess.json"
    save_session([rec], path)
    data = load_session(path)
    assert len(data["hands"]) == 1
    r = data["hands"][0]
    assert r["hand_no"] == 1
    assert r["players"][0]["name"] == "You"
    # cards are serialized as strings
    deal = r["events"][0]
    assert isinstance(deal["holes"]["0"][0], str)
    assert "As" in deal["holes"]["0"]


def test_format_hand_record_showdown():
    hand = _run_scripted_hand()
    rec = make_hand_record(
        1, 0, hand.small_blind, hand.big_blind,
        [type("P", (), {"name": p.name, "is_human": p.is_human, "stack_before": 100})()
         for p in hand.players],
        hand.events,
    )
    text = format_hand_record(rec)
    assert "Hand 1" in text
    assert "Deal" in text
    assert "Preflop" in text
    assert "raises to 40" in text
    assert "Showdown" in text


def test_format_hand_record_no_showdown():
    """Everyone folds: no-showdown result description."""
    players = [Player("A", 100), Player("B", 100)]
    deck = _deck_for(
        {0: [parse_card("As"), parse_card("Ac")],
         1: [parse_card("2c"), parse_card("3d")]},
        ["9s", "8s", "7s", "6s", "5s"],
    )
    hand = Hand(players=players, small_blind=1, big_blind=2, button_pos=0, deck=deck)

    def fn(i, legal, h):
        if i == 0:
            return ("raise_to", 100)
        return ("fold",)

    hand.decision_fn = fn
    hand.play()
    rec = make_hand_record(
        1, 0, 1, 2,
        [type("P", (), {"name": p.name, "is_human": p.is_human, "stack_before": 100})()
         for p in players],
        hand.events,
    )
    text = format_hand_record(rec)
    assert "wins" in text and "folds" in text


def test_replay_session_version_check(tmp_path):
    path = tmp_path / "sess.json"
    path.write_text(json.dumps({"version": 999, "hands": []}), encoding="utf-8")
    import pytest

    with pytest.raises(ValueError):
        load_session(path)
