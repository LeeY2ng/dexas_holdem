"""Texas Hold'em hand engine: the full state machine from deal to settlement.

Design notes:
- Pure logic, no IO. Decisions are injected via the `decision_fn(idx, legal, hand)`
  callback (human / AI / tests).
- Supports 2~9 players, arbitrary blinds, all-ins (including all-ins below the
  minimum raise), and multi-side-pot settlement.
- Chips are integers to avoid floating-point errors.
- An optional `deck` can be injected so tests control the exact deal.

Action contract (returned to decision_fn):
    ("fold",)
    ("check",)
    ("call",)
    ("raise_to", total_street_bet)   # total street bet after the raise (not the increment)
    ("all_in",)
Illegal actions raise IllegalAction.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field

from .cards import deal, new_deck, shuffle
from .evaluator import Eval, evaluate, hand_name

STREET_NAMES = {0: "Preflop", 1: "Flop", 2: "Turn", 3: "River", 4: "Showdown"}


class IllegalAction(ValueError):
    """An illegal action was attempted."""


@dataclass
class Player:
    name: str
    stack: int
    is_human: bool = False
    # Per-hand state
    hole: list[int] = field(default_factory=list)
    folded: bool = False
    all_in: bool = False
    street_bet: int = 0
    total_committed: int = 0
    has_acted: bool = False
    # Results
    won: int = 0
    best_eval: Eval | None = None

    def __post_init__(self) -> None:
        if self.stack < 0:
            raise ValueError("chips cannot be negative")


@dataclass
class LegalActions:
    """Legal actions for the current player (amounts are integer chips)."""

    to_call: int
    can_check: bool = False
    can_fold: bool = True
    can_raise: bool = False
    min_raise_to: int = 0
    max_raise_to: int = 0
    all_in_amount: int = 0

    def summary(self) -> str:
        parts = []
        if self.can_fold:
            parts.append("fold")
        if self.can_check:
            parts.append("check")
        if self.to_call > 0:
            parts.append(f"call {self.to_call}")
        if self.can_raise:
            parts.append(f"raise {self.min_raise_to}~{self.max_raise_to}")
        if self.all_in_amount > 0:
            parts.append(f"all_in {self.all_in_amount}")
        return " / ".join(parts)


@dataclass
class Hand:
    """One hand. Player stacks are updated in place (winnings are paid out).

    Optional `deck`: inject a custom card order (for tests); otherwise the deck
    is built and shuffled automatically.
    """

    players: list[Player]
    small_blind: int = 1
    big_blind: int = 2
    button_pos: int = 0
    decision_fn: Callable[[int, LegalActions, "Hand"], tuple] = field(
        default=lambda idx, legal, hand: ("check",)
    )
    on_action: Callable[[int, tuple, "Hand"], None] | None = None  # after each action
    rng: random.Random | None = None
    deck: list[int] | None = None

    def __post_init__(self) -> None:
        if not (2 <= len(self.players) <= 9):
            raise ValueError("Texas Hold'em supports 2~9 players")
        if self.small_blind <= 0 or self.big_blind <= 0:
            raise ValueError("blinds must be positive")
        self.n = len(self.players)
        self.board: list[int] = []
        self.street = 0  # 0=preflop 1=flop 2=turn 3=river
        self.current_bet = 0
        self.last_raise_size = self.big_blind
        self.hand_log: list[str] = []  # hand history lines (display/replay)
        self.events: list[dict] = []  # structured events (replay/history)

    # ---------- public read-only view ----------

    def view(self) -> dict:
        return {
            "street": self.street,
            "street_name": STREET_NAMES[self.street],
            "board": list(self.board),
            "pot": self.pot(),
            "current_bet": self.current_bet,
            "button": self.button_pos,
            "players": list(self.players),
        }

    def pot(self) -> int:
        """Total pot (sum of everything committed by all players this hand)."""
        return sum(p.total_committed for p in self.players)

    # ---------- main hand flow ----------

    def play(self) -> list[Player]:
        self._start_hand()
        deck = self.deck
        assert deck is not None  # _start_hand always builds/keeps a deck
        self._emit_street()
        self._betting_round(self._first_to_act_preflop())
        if self._hand_over():
            return self._finish_no_showdown()

        # Flop (3 cards)
        self.board.extend(deal(deck, 3))
        self.street = 1
        self._emit_street()
        self._betting_round(self._first_to_act_postflop())
        if self._hand_over():
            return self._finish_no_showdown()

        # Turn (1 card)
        self.board.extend(deal(deck, 1))
        self.street = 2
        self._emit_street()
        self._betting_round(self._first_to_act_postflop())
        if self._hand_over():
            return self._finish_no_showdown()

        # River (1 card)
        self.board.extend(deal(deck, 1))
        self.street = 3
        self._emit_street()
        self._betting_round(self._first_to_act_postflop())
        if self._hand_over():
            return self._finish_no_showdown()

        return self._showdown()

    def _emit_street(self) -> None:
        self.events.append(
            {"type": "street", "street": self.street, "board": list(self.board)}
        )

    def _start_hand(self) -> None:
        for p in self.players:
            p.hole = []
            p.folded = p.stack <= 0  # busted players sit out this hand
            p.all_in = False
            p.street_bet = 0
            p.total_committed = 0
            p.has_acted = False
            p.won = 0
            p.best_eval = None
        if not self.deck:  # no injected deck: build and shuffle one
            self.deck = new_deck()
            shuffle(self.deck, self.rng)
        elif len(self.deck) < 2 * self.n + 5:
            raise ValueError(
                f"injected deck too small: need at least {2 * self.n + 5} cards, "
                f"got {len(self.deck)}"
            )
        for p in self.players:
            p.hole = deal(self.deck, 2)
        self._post_blinds()
        self.events.append(
            {"type": "deal", "holes": {i: list(p.hole) for i, p in enumerate(self.players)}}
        )
        self.hand_log.append("Deal")

    def blind_positions(self) -> tuple[int, int]:
        """Seats of the small and big blind among the alive (stack > 0) players.

        Heads-up (2 alive): the button is the small blind. Otherwise SB is the
        first alive seat left of the button and BB the next alive one; busted
        seats are skipped. If the button seat itself is busted, the button
        moves to the first alive seat clockwise.
        """
        alive = [i for i, p in enumerate(self.players) if p.stack > 0]
        if not alive:
            return (-1, -1)
        if len(alive) == 1:
            return (alive[0], alive[0])
        btn = self.button_pos
        if self.players[btn].stack <= 0:
            btn = next(
                i for off in range(1, self.n + 1)
                if (i := (self.button_pos + off) % self.n) in alive
            )
        if len(alive) == 2:
            return (btn, next(i for i in alive if i != btn))
        sb = next(
            i for off in range(1, self.n + 1)
            if (i := (btn + off) % self.n) in alive
        )
        bb = next(
            i for off in range(1, self.n + 1)
            if (i := (sb + off) % self.n) in alive
        )
        return (sb, bb)

    def _post_blinds(self) -> None:
        sb_idx, bb_idx = self.blind_positions()
        sb = self.players[sb_idx]
        bb = self.players[bb_idx]
        self._commit(sb, min(sb.stack, self.small_blind), acted=False)
        self._commit(bb, min(bb.stack, self.big_blind), acted=False)
        self.current_bet = max(sb.street_bet, bb.street_bet)
        self.last_raise_size = self.big_blind
        self.hand_log.append(
            f"Blinds: {sb.name} SB {sb.street_bet}, {bb.name} BB {bb.street_bet}"
        )

    def _commit(self, p: Player, amount: int, acted: bool = True) -> None:
        """Moves `amount` chips from p's stack into the pot (handles all-in)."""
        if amount <= 0:
            if acted:
                p.has_acted = True  # calling 0 is equivalent to checking
            return
        if amount > p.stack:
            amount = p.stack
        p.stack -= amount
        p.street_bet += amount
        p.total_committed += amount
        if p.stack == 0:
            p.all_in = True
        if acted:
            p.has_acted = True

    # ---------- betting round ----------

    def _betting_round(self, first_index: int) -> None:
        if self._round_over():
            return
        idx = first_index
        guard = 0
        while not self._round_over():
            guard += 1
            if guard > self.n * 64:
                raise RuntimeError("betting round did not terminate")
            if self._needs_action(idx):
                legal = self._legal_actions(idx)
                action = self.decision_fn(idx, legal, self)
                self._apply_action(idx, action)
                if self._hand_over():
                    return
            idx = (idx + 1) % self.n
        self._end_street()

    def _needs_action(self, idx: int) -> bool:
        p = self.players[idx]
        if p.folded or p.all_in:
            return False
        # Must call, or has not acted this street yet (incl. BB option to check)
        if p.street_bet < self.current_bet:
            return True
        return not p.has_acted

    def _round_over(self) -> bool:
        return not any(self._needs_action(i) for i in range(self.n))

    def _end_street(self) -> None:
        for p in self.players:
            p.street_bet = 0
            p.has_acted = False
        self.current_bet = 0
        self.last_raise_size = self.big_blind

    def _legal_actions(self, idx: int) -> LegalActions:
        p = self.players[idx]
        to_call = self.current_bet - p.street_bet
        la = LegalActions(to_call=max(to_call, 0))
        if to_call <= 0:
            la.can_check = True
        # Minimum raise: current bet + last raise size (opening bet / first postflop
        # bet = big blind)
        min_raise_to = self.current_bet + self.last_raise_size
        max_raise_to = p.street_bet + p.stack
        if max_raise_to > self.current_bet:
            if min_raise_to <= max_raise_to:
                la.can_raise = True
                la.min_raise_to = min_raise_to
                la.max_raise_to = max_raise_to
            else:
                la.all_in_amount = max_raise_to  # short of the min raise: all-in only
        return la

    def _apply_action(self, idx: int, action: tuple) -> None:
        p = self.players[idx]
        kind = action[0]
        if kind == "fold":
            p.folded = True
            self.hand_log.append(f"{p.name} folds")
        elif kind == "check":
            if p.street_bet < self.current_bet:
                raise IllegalAction(
                    f"{p.name} cannot check (must call {self.current_bet - p.street_bet})"
                )
            p.has_acted = True
            self.hand_log.append(f"{p.name} checks")
        elif kind == "call":
            amount = min(p.stack, self.current_bet - p.street_bet)
            if amount < 0:
                raise IllegalAction("no need to call")
            self._commit(p, amount)
            self.hand_log.append(
                f"{p.name} calls {amount}" + (" (all-in)" if p.all_in else "")
            )
        elif kind == "raise_to":
            amount = int(action[1])
            la = self._legal_actions(idx)
            if amount < la.min_raise_to or amount > la.max_raise_to:
                raise IllegalAction(
                    f"{p.name}'s raise {amount} is outside legal range "
                    f"{la.min_raise_to}~{la.max_raise_to}"
                )
            raise_size = amount - self.current_bet
            if raise_size >= self.last_raise_size:
                self.last_raise_size = raise_size
            self.current_bet = amount
            self._commit(p, amount - p.street_bet)
            self.hand_log.append(
                f"{p.name} raises to {amount}" + (" (all-in)" if p.all_in else "")
            )
        elif kind == "all_in":
            amount = p.street_bet + p.stack
            raise_size = amount - self.current_bet
            if raise_size >= self.last_raise_size:
                self.last_raise_size = raise_size
            self.current_bet = max(self.current_bet, amount)
            self._commit(p, p.stack)
            self.hand_log.append(f"{p.name} goes all-in {amount}")
        else:
            raise IllegalAction(f"unknown action: {action!r}")
        self._emit_action(idx, action)
        if self.on_action is not None:
            self.on_action(idx, action, self)

    def _emit_action(self, idx: int, action: tuple) -> None:
        p = self.players[idx]
        self.events.append(
            {
                "type": "action",
                "idx": idx,
                "action": list(action),
                "street": self.street,
                "street_bet": p.street_bet,
                "pot": self.pot(),
                "all_in": p.all_in,
            }
        )

    # ---------- acting order ----------

    def _first_to_act_preflop(self) -> int:
        """Preflop first actor: heads-up the button (SB) acts first; otherwise
        UTG = first alive player left of the big blind."""
        sb_idx, bb_idx = self.blind_positions()
        alive = [i for i, p in enumerate(self.players) if p.stack > 0]
        if len(alive) == 2:
            return sb_idx  # heads-up: button (SB) acts first
        for off in range(1, self.n + 1):
            idx = (bb_idx + off) % self.n
            if idx in alive:
                return idx
        return bb_idx

    def _first_to_act_postflop(self) -> int:
        """Postflop: first active player left of the button."""
        for off in range(1, self.n + 1):
            idx = (self.button_pos + off) % self.n
            if not self.players[idx].folded:
                return idx
        return self.button_pos

    # ---------- settlement ----------

    def _hand_over(self) -> bool:
        return sum(1 for p in self.players if not p.folded) <= 1

    def _finish_no_showdown(self) -> list[Player]:
        winner = next(p for p in self.players if not p.folded)
        total = self.pot()
        winner.won = total
        self.hand_log.append(f"{winner.name} wins {total} (others folded)")
        self.events.append(
            {
                "type": "result",
                "showdown": False,
                "winners": {i: p.won for i, p in enumerate(self.players) if p.won > 0},
            }
        )
        self._payout()
        return self.players

    def _payout(self) -> None:
        """Adds each player's winnings back to their stack."""
        for p in self.players:
            p.stack += p.won

    def _showdown(self) -> list[Player]:
        for p in self.players:
            if not p.folded:
                p.best_eval = evaluate(p.hole + self.board)
        pots = self._side_pots()
        distributed = 0
        for amount, eligible in pots:
            winners = self._pot_winners(eligible)
            base, rem = divmod(amount, len(winners))
            for k, idx in enumerate(winners):
                share = base + (1 if k < rem else 0)
                self.players[idx].won += share
                distributed += share
        total_pot = self.pot()
        assert distributed == total_pot, (
            f"pot distribution mismatch: {distributed} != {total_pot}"
        )
        self._payout()
        for p in self.players:
            if p.won > 0 and p.best_eval is not None:
                self.hand_log.append(
                    f"{p.name} wins {p.won} with {hand_name(p.best_eval)}"
                )
        self.events.append(
            {
                "type": "result",
                "showdown": True,
                "board": list(self.board),
                "hands": [
                    {"idx": i, "hole": list(p.hole), "folded": p.folded,
                     "best_eval": list(p.best_eval) if p.best_eval else None}
                    for i, p in enumerate(self.players)
                ],
                "winners": {i: p.won for i, p in enumerate(self.players) if p.won > 0},
            }
        )
        return self.players

    def _side_pots(self) -> list[tuple[int, list[int]]]:
        """Builds (amount, eligible players) pots by contribution level.

        Folded players' chips are dead money: counted in the layer amount but
        not contested; if nobody contests a layer, the dead money merges into
        the layer below.
        """
        contrib = [(i, p.total_committed) for i, p in enumerate(self.players)]
        pots: list[tuple[int, list[int]]] = []
        prev = 0
        for level in sorted({c for _, c in contrib if c > 0}):
            contributors = [i for i, c in contrib if c >= level]
            eligible = [i for i in contributors if not self.players[i].folded]
            amt = (level - prev) * len(contributors)
            if eligible:
                pots.append((amt, eligible))
            elif pots:
                pots[-1] = (pots[-1][0] + amt, pots[-1][1])  # dead money merges down
            prev = level
        return pots

    def _pot_winners(self, eligible: list[int]) -> list[int]:
        best = max(
            ev for i in eligible
            if (ev := self.players[i].best_eval) is not None
        )
        winners = [i for i in eligible if self.players[i].best_eval == best]
        # Left of the button first; splits odd chips in that order
        winners.sort(key=lambda i: (i - self.button_pos) % self.n)
        return winners

    def board_str(self) -> str:
        from .cards import cards_str

        return cards_str(self.board) if self.board else "-"


def simulate_hand(
    stacks: list[int],
    decision_fn: Callable[[int, LegalActions, Hand], tuple],
    small_blind: int = 1,
    big_blind: int = 2,
    names: list[str] | None = None,
    rng: random.Random | None = None,
    deck: list[int] | None = None,
) -> list[Player]:
    """Convenience: plays one hand with the given stacks and decision function."""
    names = names or [f"P{i}" for i in range(len(stacks))]
    players = [Player(name=n, stack=s) for n, s in zip(names, stacks)]
    hand = Hand(
        players=players,
        small_blind=small_blind,
        big_blind=big_blind,
        decision_fn=decision_fn,
        rng=rng,
        deck=deck,
    )
    hand.play()
    return players
