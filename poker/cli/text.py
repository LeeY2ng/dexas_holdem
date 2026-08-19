"""Plain-text table UI: state rendering + player input.

Interactive terminals use an arrow-key menu (Left/Right to select, Enter to
confirm, q to quit; raising opens a numeric input popup). Non-interactive
(piped) input falls back to the plain-text parser below so tests, recording
and scripting keep working unchanged.
"""

from __future__ import annotations

import fcntl
import os
import select
import sys
import time

from ..core.cards import cards_str
from ..core.engine import STREET_NAMES
from ..core.evaluator import hand_name

try:
    import termios
    import tty
except ImportError:  # pragma: no cover - non-Unix
    termios = None  # type: ignore[assignment]
    tty = None  # type: ignore[assignment]

_HAS_TTY = termios is not None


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


def human_decision(idx: int, legal, hand, redraw=None) -> tuple:
    """Gets the player's action: arrow-key menu widget on a terminal, plain input otherwise.

    redraw: callback that re-renders the table (used to clear the quit box
    after cancelling it from the menu).
    """
    p = hand.players[idx]
    if _HAS_TTY and sys.stdin.isatty():
        return ActionMenu(idx, legal, hand, p, redraw).run()
    return _text_decision(idx, legal, hand)


def _text_decision(idx: int, legal, hand) -> tuple:
    """Non-interactive: plain text input with the legacy parser (pipes/tests)."""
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


# ---------- interactive menu (arrow keys) ----------

def _read_key_raw(fd: int) -> str:
    """Reads one key assuming the terminal is already in raw mode."""
    ch = os.read(fd, 1).decode()
    if ch == "\x1b":
        # Arrow keys arrive as ESC [ A/B/C/D in one burst, so the tail is
        # already queued. Read it non-blocking: if nothing is there it was
        # a lone Esc and must not swallow the next key.
        flags = fcntl.fcntl(fd, fcntl.F_GETFL)
        fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        try:
            seq = ""
            for _ in range(2):
                try:
                    seq += os.read(fd, 1).decode()
                except (BlockingIOError, OSError):
                    break
        finally:
            fcntl.fcntl(fd, fcntl.F_SETFL, flags)
        if seq == "[A":
            return "UP"
        if seq == "[B":
            return "DOWN"
        if seq == "[C":
            return "RIGHT"
        if seq == "[D":
            return "LEFT"
        return "ESC"
    if ch in ("\r", "\n"):
        return "ENTER"
    if ch in ("\x7f", "\b"):
        return "BACKSPACE"
    return ch


def _get_key() -> str:
    assert termios is not None and tty is not None
    """Reads one key from stdin in raw mode; returns a name or a single char.

    Uses unbuffered os.read: a buffered file object would pre-read the arrow
    sequence tail into its own buffer, hiding it from the follow-up reads.
    """
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        return _read_key_raw(fd)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def _pause_with_esc(seconds: float, on_escape) -> None:
    assert termios is not None and tty is not None
    """Pauses for `seconds` while listening for Esc.

    The terminal stays in raw mode for the whole pause so a lone Esc is
    readable; on_escape() is invoked when Esc is pressed (it may raise
    SystemExit to quit, or return to continue). Returns early after a
    cancelled confirmation.
    """
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        deadline = time.time() + seconds
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                break
            r, _, _ = select.select([fd], [], [], min(remaining, 0.2))
            if not r:
                continue
            key = _read_key_raw(fd)
            if key == "ESC":
                on_escape()  # may raise SystemExit (quit) or return (cancel)
                break  # stop the pause after a cancelled confirmation
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def show_quit_box() -> str:
    """Draws a centered quit-confirmation box; returns 'quit' or 'cancel'.

    Two options side by side, chosen with Left/Right, confirmed with Enter.
    The terminal is expected to be in raw mode (called from _pause_with_esc).
    """
    try:
        cols, rows = os.get_terminal_size()
    except OSError:  # pragma: no cover
        cols, rows = 80, 24
    box = [
        "╭────────────────────────╮",
        "│                        │",
        "│     Quit the game?     │",
        "│                        │",
        "│                        │",  # options row (drawn dynamically)
        "│                        │",
        "╰────────────────────────╯",
    ]
    width = max(len(line) for line in box)
    x = max((cols - width) // 2, 0)
    y = max((rows - len(box)) // 2, 0)
    fd = sys.stdin.fileno()
    for i, line in enumerate(box):
        if i != 4:  # options row drawn separately
            sys.stdout.write(f"\x1b[{y + i};{x + 1}H{line}")
    sys.stdout.flush()

    sel = 0  # 0 = quit (default), 1 = continue
    while True:
        # content row is 24 chars wide: "   quit      continue   "
        if sel == 0:
            row = "│   \x1b[7mquit\x1b[0m      continue   │"
        else:
            row = "│   quit      \x1b[7mcontinue\x1b[0m   │"
        sys.stdout.write(f"\x1b[{y + 4};{x + 1}H" + row)
        sys.stdout.flush()
        key = _read_key_raw(fd)
        if key in ("LEFT", "RIGHT"):
            sel = 1 - sel
        elif key == "ENTER":
            return "quit" if sel == 0 else "cancel"
        elif key in ("ESC", "q", "Q"):
            return "cancel"


def _render_line(text: str, show_cursor: bool = False) -> None:
    """Overwrites the current terminal line with `text` (no newline).

    Hides the terminal cursor while the menu is shown, and shows it (blinking)
    while the amount popup is being typed.
    """
    sys.stdout.write("\x1b[?25" + ("h" if show_cursor else "l"))  # show/hide cursor
    sys.stdout.write("\r\x1b[2K" + text)
    sys.stdout.flush()


def _restore_cursor() -> None:
    sys.stdout.write("\x1b[?25h")
    sys.stdout.flush()


class ActionMenu:
    """A single-line interactive widget for choosing an action.

    TUI principle: the terminal is a shared grid; a widget owns a region and
    updates it by moving the cursor to the region and overwriting the line
    (carriage return + clear-line), never by printing new lines. The action
    menu and the raise amount popup share the same line, so opening the popup
    overwrites the menu in place and cancelling it restores the menu on the
    very same line — it never jumps to the next line.
    """

    def __init__(self, idx: int, legal, hand, p, redraw=None) -> None:
        self.idx = idx
        self.legal = legal
        self.hand = hand
        self.p = p
        self.redraw = redraw  # callback to redraw the table after cancel
        self.options: list[tuple[str, str]] = []
        if legal.can_fold:
            self.options.append(("fold", "fold"))
        if legal.can_check:
            self.options.append(("check", "check"))
        if legal.to_call > 0:
            self.options.append(("call", f"call {legal.to_call}"))
        if legal.can_raise:
            self.options.append(("raise", f"raise {legal.min_raise_to}~{legal.max_raise_to}"))
        if legal.all_in_amount > 0:
            self.options.append(("all_in", f"all-in {legal.all_in_amount}"))

    def run(self) -> tuple:
        if not self.options:
            raise SystemExit(0)
        default = next(
            (i for i, (k, _) in enumerate(self.options) if k in ("check", "call")), 0
        )
        sel = default
        while True:
            self._draw_menu(sel)
            key = _get_key()
            if key == "LEFT":
                sel = (sel - 1) % len(self.options)
            elif key == "RIGHT":
                sel = (sel + 1) % len(self.options)
            elif key == "ENTER":
                kind = self.options[sel][0]
                if kind == "raise":
                    # The popup overwrites the same line (no newline), so
                    # cancelling restores the menu in place.
                    amount = self._amount_popup()
                    if amount is None:
                        continue
                    return ("raise_to", amount)
                return (kind,)
            elif key == "ESC":
                # Unified exit: same confirmation box as during AI actions.
                assert termios is not None and tty is not None
                fd = sys.stdin.fileno()
                old = termios.tcgetattr(fd)
                try:
                    tty.setraw(fd)
                    choice = show_quit_box()
                finally:
                    termios.tcsetattr(fd, termios.TCSADRAIN, old)
                if choice == "quit":
                    _restore_cursor()
                    print()
                    raise SystemExit(0)
                if self.redraw is not None:
                    self.redraw()  # clear the box, restore the table

    def _draw_menu(self, sel: int) -> None:
        line = "  ".join(
            f"\x1b[7m{label}\x1b[0m" if i == sel else label
            for i, (_, label) in enumerate(self.options)
        )
        _render_line(line)

    def _amount_popup(self) -> int | None:
        """Numeric popup on the same line: digits, backspace, Enter, Esc."""
        text = ""
        msg = ""
        base = "raise to: ["
        while True:
            if msg:
                _render_line(f"{base}{text}_]   {msg}", show_cursor=True)
            else:
                _render_line(
                    f"{base}{text}_]   (min {self.legal.min_raise_to} ~ "
                    f"max {self.legal.max_raise_to})",
                    show_cursor=True,
                )
            # place the blinking cursor right after the typed text (on the "_")
            sys.stdout.write(f"\x1b[{len(base) + len(text) + 1}G")
            sys.stdout.flush()
            key = _get_key()
            if key in "0123456789":
                if len(text) < 9:
                    text += key
                msg = ""
            elif key == "BACKSPACE":
                text = text[:-1]
                msg = ""
            elif key == "ENTER":
                try:
                    value = int(text) if text else -1
                except ValueError:
                    value = -1
                if self.legal.min_raise_to <= value <= self.legal.max_raise_to:
                    return value
                msg = f"invalid: must be {self.legal.min_raise_to}~{self.legal.max_raise_to}"
                text = ""
            elif key == "ESC":
                return None  # cancel: the menu loop redraws the options on this line
