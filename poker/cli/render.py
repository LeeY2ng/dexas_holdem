"""Rich table rendering: a split view.

Left (fixed layout): the poker table viewed from above — players sit around the
table in horizontal rows (you at the bottom), each showing name/position,
remaining chips, current bet (or state), and hole cards. The board is shown as
rounded-corner cards in the center, plus pot/bet/odds lines. Right: the action
log.

Color policy: inside a card only the suit glyph is colored (red hearts/
diamonds; spades/clubs keep the terminal default); ranks and frames have no
color. The rest of the interface (labels, pot/bet highlights, panels, log) may
use color freely.
"""

from __future__ import annotations

from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from ..core.cards import card_str, rank_of, suit_of
from ..core.engine import STREET_NAMES
from ..core.evaluator import evaluate, hand_name

_RED_SUITS = {1, 2}  # hearts, diamonds

# Display-only Unicode suit glyphs (CLI layer; core keeps plain s/h/d/c letters)
# The heart is U+2665 followed by U+FE0E (VARIATION SELECTOR-15, text
# presentation): some fonts/terminals otherwise render the bare heart with a
# much wider glyph (or emoji-style), breaking visual consistency with the other
# suits. The variation selector forces text presentation and is zero-width.
_SUIT_GLYPHS = {0: "♠", 1: "♥\ufe0e", 2: "♦", 3: "♣"}

LOG_TAIL_DEFAULT = 30
_MAX_CARDS_PER_ROW = 4


def _suit_style(suit: int) -> str:
    """Style for a suit glyph: red for hearts/diamonds, default otherwise."""
    return "bold red" if suit in _RED_SUITS else "bold"


def card_text(card: int) -> Text:
    """One card's suit glyph, colored; the only colored element in a card."""
    s = card_str(card)
    return Text(s, style=_suit_style(suit_of(card)))


def cards_text(cards: list[int]) -> Text:
    t = Text()
    for i, c in enumerate(cards):
        if i:
            t.append(" ")
        t.append_text(card_text(c))
    return t


def _big_card(card: int) -> Text:
    """One rounded-corner card: rank and suit glyph colored, frame uncolored."""
    s = card_str(card)
    rank, suit = s[0], suit_of(card)
    style = _suit_style(suit)

    def frame(line: str) -> Text:
        return Text(line, style="bold")  # frame: no color, just bold

    def row(left: str, middle: str, right: str) -> Text:
        t = Text()
        t.append(left, style="bold")     # frame pipe: no color
        t.append(middle, style=style)    # rank / glyph: colored
        t.append(right, style="bold")    # frame pipe: no color
        return t

    t = Text()
    t.append_text(frame("╭─────╮\n"))
    t.append_text(row("│", f"{rank}    ", "│\n"))
    t.append_text(row("│  ", _SUIT_GLYPHS[suit], "  │\n"))
    t.append_text(row("│    ", rank, "│\n"))
    t.append_text(frame("╰─────╯\n"))
    return t


def _board_area(hand) -> Table:
    """The board shown as big horizontal cards (empty placeholder preflop)."""
    row = Table.grid(padding=(0, 1))
    if hand.board:
        for _ in hand.board:
            row.add_column(width=7)
        row.add_row(*[_big_card(c) for c in hand.board])
    else:
        row.add_column(width=7)
        row.add_row(
            Text("╭─────╮\n│     │\n│     │\n│     │\n╰─────╯\n", style="bold")
        )
    return row


def _state_markers(hand, idx: int) -> str:
    n = hand.n
    marks = []
    if idx == hand.button_pos:
        marks.append("BTN")
    if hand.n == 2:
        if idx == hand.button_pos:
            marks.append("SB")
        elif idx == (hand.button_pos + 1) % n:
            marks.append("BB")
    else:
        if idx == (hand.button_pos + 1) % n:
            marks.append("SB")
        elif idx == (hand.button_pos + 2) % n:
            marks.append("BB")
    return ",".join(marks) if marks else ""


def _state_text(p) -> str:
    """Bet/state: current street bet, or a state label."""
    if p.folded:
        return "folded"
    if p.all_in:
        return "all-in"
    if p.stack <= 0:
        return "out"
    if p.street_bet > 0:
        return f"bet ${p.street_bet}"
    return "-"


def _hand_hint(hand) -> Text | None:
    """Best hand you can currently make with your hole cards and the board.

    Preflop (no board) there is no 5-card hand yet, so show the starting-hand
    character instead (pocket pair / suited / offsuit).
    """
    me = next((p for p in hand.players if p.is_human), None)
    if me is None or me.folded or not me.hole:
        return None
    if hand.board:
        ev = evaluate(me.hole + hand.board)
        return Text.assemble("Best: ", Text(hand_name(ev), style="bold yellow"))
    c1, c2 = me.hole
    if rank_of(c1) == rank_of(c2):
        desc = f"Pocket pair ({card_str(c1)[0]}s)"
    elif suit_of(c1) == suit_of(c2):
        desc = f"Suited {card_str(c1)[0]}-{card_str(c2)[0]}"
    else:
        desc = f"Offsuit {card_str(c1)[0]}-{card_str(c2)[0]}"
    return Text.assemble("Hand: ", Text(desc, style="bold yellow"))


def _your_hand_area(hand) -> Table:
    """Your two hole cards as big cards (same style as the board)."""
    row = Table.grid(padding=(0, 1))
    me = next((p for p in hand.players if p.is_human), None)
    if me is not None and me.hole and not me.folded:
        for _ in me.hole:
            row.add_column(width=7)
        row.add_row(*[_big_card(c) for c in me.hole])
    else:
        row.add_column(width=7)
        row.add_row(
            Text("╭─────╮\n│     │\n│     │\n│     │\n╰─────╯\n", style="bold")
        )
    return row


def _player_card(p, markers: str, acting: bool = False) -> Text:
    """One vertical player card: name/markers, chips, bet/state."""
    t = Text()
    name_line = f"{p.name} {markers}".strip()
    if acting:
        name_line = "▶ " + name_line
        t.append(name_line + "\n", style="bold reverse yellow")
    else:
        t.append(name_line + "\n", style="bold")
    t.append(f"${p.stack}\n")
    state = _state_text(p)
    if p.all_in:
        t.append(state + "\n", style="bold yellow")
    elif p.folded or p.stack <= 0 or state == "-":
        t.append(state + "\n", style="dim")
    else:
        t.append(state + "\n", style="yellow")
    return t


def _player_row(hand, indices: list[int], acting_idx: int | None = None) -> Table:
    """One horizontal row of player cards (columns equally split)."""
    row = Table.grid(padding=(0, 1), expand=True)
    for _ in indices:
        row.add_column(ratio=1, justify="center")
    cards = [
        _player_card(hand.players[i], _state_markers(hand, i), acting=(i == acting_idx))
        for i in indices
    ]
    row.add_row(*cards)
    return row


def _split_seats(hand) -> tuple[list[int], list[int]]:
    """Splits seats into a top row (opponents) and a bottom row (you first)."""
    n = len(hand.players)
    me = next((i for i, p in enumerate(hand.players) if p.is_human), 0)
    others = [i for i in range(n) if i != me]
    top = others[:_MAX_CARDS_PER_ROW]
    bottom = [me] + others[_MAX_CARDS_PER_ROW:]
    return top, bottom


def _table_side(
    hand, hand_no: int, hud_text: str | None,
    action_text: str | None = None, acting_idx: int | None = None,
) -> Panel:
    """The left, fixed-layout table panel.

    action_text: a banner line showing who is acting / what was done.
    acting_idx: player whose card gets highlighted.
    """
    street = STREET_NAMES.get(hand.street, "?")

    header = Text(
        f"Hand {hand_no} | Blinds {hand.small_blind}/{hand.big_blind} | {street}",
        style="bold cyan",
    )

    top, bottom = _split_seats(hand)
    center = Group(
        Text(""),
        _player_row(hand, top, acting_idx),
        Text(""),
        Text("BOARD", style="bold cyan"),
        _board_area(hand),
        Text(""),
        Text.assemble(
            Text("Pot: ", style="bold"),
            Text(f"${hand.pot()}", style="bold yellow"),
            Text("      Current bet: "),
            Text(f"${hand.current_bet}", style="bold reverse yellow"),
        ),
        Text(""),
        Text("YOUR HAND", style="bold cyan"),
        _your_hand_area(hand),
        _hand_hint(hand) if _hand_hint(hand) is not None else Text(""),
        Text(""),
        _player_row(hand, bottom, acting_idx),
        Text(""),
    )

    parts: list = [header, center]
    if action_text:
        parts.insert(
            0, Text.assemble(Text("▶ ", style="bold"),
                             Text(action_text, style="bold reverse yellow"))
        )
    if hud_text:
        parts.append(Text.assemble("Odds: ", Text(hud_text, style="bold yellow")))
    return Panel(Group(*parts), title="Table", border_style="green", padding=(0, 1))


def _log_side(hand, log_tail: int) -> Panel:
    """The right action-log panel."""
    lines = hand.hand_log[-log_tail:]
    body = Text("\n".join("  " + line for line in lines), style="dim")
    return Panel(body, title="Log", border_style="blue", padding=(0, 1))


def render_view(
    hand, hand_no: int, log_tail: int = LOG_TAIL_DEFAULT, hud_text: str | None = None,
    action_text: str | None = None, acting_idx: int | None = None,
) -> Panel:
    """Renders the split view: fixed table on the left, log on the right."""
    left = _table_side(hand, hand_no, hud_text, action_text, acting_idx)
    right = _log_side(hand, log_tail)

    grid = Table.grid(expand=True)
    grid.add_column(ratio=7)
    grid.add_column(ratio=3)
    grid.add_row(left, right)

    return Panel(grid, title="Texas Hold'em", border_style="cyan", padding=(0, 1))


def print_view(
    hand,
    hand_no: int,
    console: Console | None = None,
    log_tail: int = LOG_TAIL_DEFAULT,
    hud_text: str | None = None,
    action_text: str | None = None,
    acting_idx: int | None = None,
) -> None:
    (console or Console()).print(
        render_view(hand, hand_no, log_tail, hud_text, action_text, acting_idx)
    )
