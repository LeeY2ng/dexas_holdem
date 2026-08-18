"""In-game live win-rate HUD tests."""

import io
import re

from rich.console import Console

from poker.cli.render import print_view
from poker.commands.play import hero_hud_text
from poker.config import default_config
from poker.core.cards import parse_card
from poker.core.engine import Hand, Player


def _mid_hand(street=1, board_cards=None):
    """Builds an in-progress hand (2 players, hero dealt)."""
    players = [
        Player("You", 200, is_human=True, hole=[parse_card("As"), parse_card("Ac")]),
        Player("Alice", 200, hole=[parse_card("Kh"), parse_card("Qh")]),
    ]
    hand = Hand(players=players, small_blind=1, big_blind=2, deck=[])
    hand.street = street
    hand.board = [parse_card(c) for c in (board_cards or [])]
    return hand


def test_hud_text_returns_percentages():
    cfg = default_config()
    cfg.hud_sims = 5_000
    hand = _mid_hand(street=0)  # preflop AA vs random
    text = hero_hud_text(hand, cfg)
    assert text is not None
    m = re.search(r"Win (\d+\.\d)%", text)
    assert m is not None
    win = float(m.group(1))
    assert 80 <= win <= 90  # AA heads-up preflop is about 85%


def test_hud_text_after_board():
    cfg = default_config()
    cfg.hud_sims = 5_000
    hand = _mid_hand(street=1, board_cards=["2s", "3c", "4d"])
    text = hero_hud_text(hand, cfg)
    assert text is not None and "Lose" in text


def test_hud_text_none_when_folded():
    cfg = default_config()
    hand = _mid_hand()
    hand.players[0].folded = True
    assert hero_hud_text(hand, cfg) is None


def test_render_view_includes_hud():
    hand = _mid_hand(street=1, board_cards=["2s", "3c", "4d"])
    buf = io.StringIO()
    console = Console(file=buf, width=100, force_terminal=False)
    print_view(hand, 1, console, hud_text="Win 84.0% / Tie 1.0% / Lose 15.0%")
    out = buf.getvalue()
    assert "Odds" in out
    assert "84.0%" in out
    assert "BOARD" in out and "Pot:" in out


def test_hand_hint_postflop():
    """翻牌后：显示当前能凑出的最佳牌型。"""
    from poker.cli.render import _hand_hint

    hand = _mid_hand(street=1, board_cards=["2s", "3c", "4d"])
    text = _hand_hint(hand).plain
    assert text.startswith("Best: ")
    assert "One Pair" in text  # AA + 低公共牌 = 一对 A


def test_hand_hint_preflop():
    """翻牌前：显示底牌特征（口袋对/同花/非同花）。"""
    from poker.cli.render import _hand_hint

    hand = _mid_hand(street=0)  # AA
    text = _hand_hint(hand).plain
    assert text.startswith("Hand: ")
    assert "Pocket pair" in text
