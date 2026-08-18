"""`poker replay`: replays a recorded session."""

from __future__ import annotations

from ..replay import format_hand_record, load_session


def run_replay(path: str, all_at_once: bool = False) -> None:
    try:
        from rich.console import Console

        console = Console()
    except ImportError:  # pragma: no cover
        console = None

    emit = console.print if console else print
    data = load_session(path)
    hands = data["hands"]
    emit(f"Session created at {data.get('created', '?')}, {len(hands)} hands")
    if all_at_once:
        for rec in hands:
            emit("=" * 50)
            emit(format_hand_record(rec))
        return
    for i, rec in enumerate(hands):
        emit("=" * 50)
        emit(format_hand_record(rec))
        if i < len(hands) - 1:
            try:
                input("Press Enter to continue (Ctrl-C to quit, --all to show everything)...")
            except EOFError:
                return
