"""`poker play`: a full session against the AI.

v0.4: config system (config.json + CLI args) + in-game live win-rate HUD.
v1.0: --record saves the session for `poker replay`.
Falls back to plain text rendering when Rich is unavailable.
"""

from __future__ import annotations

import random
from dataclasses import replace

from ..ai.bot import Bot
from ..config import Config
from ..core.engine import Hand, Player
from ..replay import make_hand_record, save_session

# Renderer: prefer Rich, fall back to plain text
try:
    from rich.console import Console
    from rich.text import Text

    from ..cli.render import cards_text, print_view

    RICH = True
except ImportError:  # pragma: no cover
    RICH = False


def _format_action(idx: int, action: tuple, legal, hand) -> str:
    """Formats an Action as an English description (for live printing)."""
    p = hand.players[idx]
    kind = action[0]
    if kind == "fold":
        return f"{p.name} folds"
    if kind == "check":
        return f"{p.name} checks"
    if kind == "call":
        return f"{p.name} calls {legal.to_call}"
    if kind == "raise_to":
        return f"{p.name} raises to {action[1]}"
    if kind == "all_in":
        return f"{p.name} goes all-in {p.street_bet + p.stack}"
    return f"{p.name} acts"


def hero_hud_text(hand: Hand, cfg: Config) -> str | None:
    """Computes the hero's current live win-rate text (HUD). Opponents are random."""
    p = hand.players[0]
    if p.folded or not p.hole:
        return None
    alive_opps = sum(1 for q in hand.players if not q.folded and q is not p)
    if alive_opps == 0:
        return None
    try:
        from ..core.equity_np import monte_carlo_np

        res = monte_carlo_np(
            p.hole, [None] * alive_opps, board=hand.board, n_sims=cfg.hud_sims
        )
    except ImportError:  # pragma: no cover
        from ..core.equity import monte_carlo

        res = monte_carlo(
            p.hole, [None] * alive_opps, board=hand.board,
            n_sims=min(cfg.hud_sims, 3000),
        )
    return f"Win {res['win'] * 100:.1f}%  Tie {res['tie'] * 100:.1f}%  Lose {res['lose'] * 100:.1f}%"


def play_session(cfg: Config, record_path: str | None = None) -> None:
    rng = random.Random(cfg.rng_seed)
    console = Console() if RICH else None
    emit = console.print if console else print

    if RICH:
        from ..cli.text import human_decision
    else:  # pragma: no cover
        from ..cli.text import (
            human_decision,
            show_hand_header,
            show_hole_cards,
            show_showdown,
            show_stacks,
        )

    players = [Player(cfg.human_name, cfg.starting_stack, is_human=True)]
    bot_by_idx: dict[int, Bot] = {}
    for i, name in enumerate(cfg.ai_names[: max(0, cfg.num_players - 1)]):
        players.append(Player(name, cfg.starting_stack))
        bot = Bot(name, difficulty=cfg.ai_difficulty, rng=rng)
        bot.style = replace(bot.style, equity_sims=cfg.equity_sims)
        bot_by_idx[len(players) - 1] = bot

    emit(
        f"Welcome! Blinds {cfg.small_blind}/{cfg.big_blind}, starting stack "
        f"${cfg.starting_stack}, AI difficulty: {cfg.ai_difficulty}, players: {cfg.num_players}"
    )
    emit("Keys: f=fold c=check/call call=call r=raise r N=raise to N a=all-in q=quit")
    if record_path:
        emit(f"Recording session to: {record_path}")

    records: list[dict] = []
    current_hand: Hand | None = None
    try:
        button = 0
        hand_no = 0
        while sum(1 for p in players if p.stack > 0) >= 2:
            hand_no += 1

            def decide(idx: int, legal, hand: Hand) -> tuple:
                if idx == 0 and players[0].is_human:
                    if RICH:
                        if console.is_terminal:
                            console.clear()  # fixed layout in interactive mode
                        print_view(hand, hand_no, console, hud_text=hero_hud_text(hand, cfg),
                                   action_text="Your turn", acting_idx=0)

                        def redraw() -> None:
                            console.clear()
                            print_view(hand, hand_no, console,
                                       hud_text=hero_hud_text(hand, cfg),
                                       action_text="Your turn", acting_idx=0)

                        return human_decision(idx, legal, hand, redraw)
                    return human_decision(idx, legal, hand)
                action = bot_by_idx[idx].act(idx, legal, hand)
                emit(f"  {_format_action(idx, action, legal, hand)}")
                return action

            def on_action(idx: int, action: tuple, hand: Hand) -> None:
                """After an AI action: redraw with a banner so the human sees it happen."""
                if idx == 0 or not RICH:
                    return  # human actions are driven by the prompt; text fallback skips
                if console.is_terminal:
                    console.clear()
                    action_text = hand.hand_log[-1] if hand.hand_log else ""
                    print_view(hand, hand_no, console, hud_text=hero_hud_text(hand, cfg),
                               action_text=action_text, acting_idx=idx)

                    from ..cli.text import _pause_with_esc, _restore_cursor, show_quit_box

                    def on_escape() -> None:
                        if show_quit_box() == "quit":
                            _restore_cursor()
                            raise SystemExit(0)
                        # cancelled: redraw the table to clear the box
                        console.clear()
                        print_view(hand, hand_no, console,
                                   hud_text=hero_hud_text(hand, cfg),
                                   action_text=action_text, acting_idx=idx)

                    _pause_with_esc(2.0, on_escape)

            snapshot = [
                type("P", (), {"name": p.name, "is_human": p.is_human,
                               "stack_before": p.stack})()
                for p in players
            ]
            hand = Hand(
                players=players,
                small_blind=cfg.small_blind,
                big_blind=cfg.big_blind,
                button_pos=button,
                decision_fn=decide,
                on_action=on_action,
                rng=rng,
            )
            current_hand = hand
            if not RICH:  # pragma: no cover
                show_hand_header(hand, hand_no)
                if players[0].stack > 0:
                    show_hole_cards(hand, 0)
            hand.play()

            if RICH:
                if console.is_terminal:
                    console.clear()
                print_view(hand, hand_no, console, log_tail=20)
                shown = [p for p in players if p.won > 0 and not p.folded]
                if any(p.best_eval is not None for p in players):
                    emit(
                        Text.assemble(
                            "Showdown: Board ",
                            cards_text(hand.board) if hand.board else Text("-", style="dim"),
                        )
                    )
                    for p in players:
                        if p.folded or not p.hole:
                            continue
                        emit(f"  {p.name}: {cards_text(p.hole)}  won ${p.won}")
                else:
                    emit("No showdown: " + ", ".join(f"{p.name} won ${p.won}" for p in shown))
                emit("Chips: " + "  ".join(f"{p.name} ${p.stack}" for p in players))
                if console.is_terminal:
                    input("  [Enter] next hand...")  # let the human read the result
            else:  # pragma: no cover
                show_showdown(hand, players)
                show_stacks(players)
            records.append(
                make_hand_record(
                    hand_no, button, cfg.small_blind, cfg.big_blind, snapshot, hand.events
                )
            )
            button = (button + 1) % len(players)
    except SystemExit:
        # Player quit with q: record the in-progress hand (if any), then save
        if (
            current_hand is not None
            and current_hand.events
            and not any(r["hand_no"] == hand_no for r in records)
        ):
            records.append(
                make_hand_record(
                    hand_no, button, cfg.small_blind, cfg.big_blind, snapshot,
                    current_hand.events,
                )
            )
        if record_path and records:
            save_session(records, record_path)
            emit(f"Saved {len(records)} hand records to {record_path}")
        raise

    winner = max(players, key=lambda p: p.stack)
    emit("\n" + "=" * 60)
    emit(f"Game over! Winner: {winner.name} (${winner.stack})")
    if record_path:
        save_session(records, record_path)
        emit(f"Saved {len(records)} hand records to {record_path}")
