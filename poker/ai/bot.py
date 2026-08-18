"""AI opponents: parameterized styles + position awareness + difficulties (v0.2).

- BotStyle: tightness (how often to enter pots), aggression, bluff frequency,
  fold-to-raise tendency
- Difficulty presets: easy / medium / hard, each a set of style parameters
- Preflop: starting-hand tiering (tier 0~4) + position decides whether to enter/raise
- Postflop: on-the-fly Monte Carlo equity vs pot odds
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from ..core.equity import monte_carlo

# ---------- starting-hand tiers ----------

_SUITED_TIER4 = frozenset({(12, 11)})  # AKs
_SUITED_TIER3 = frozenset({(12, 10), (11, 10)})  # AQs KQs
_SUITED_TIER2 = frozenset(
    {(12, 9), (12, 8), (11, 9), (11, 8), (10, 9), (9, 8)}
)  # AJs ATs KJs KTs QJs JTs
_SUITED_TIER1 = frozenset(
    {(12, 0), (12, 1), (12, 2), (12, 3), (12, 4), (12, 5), (12, 6), (12, 7),
     (10, 8), (9, 7), (8, 7), (7, 6), (6, 5), (5, 4), (4, 3), (3, 2)}
)  # Axs QTs two-gap suited connectors 54s+
_OFFSUIT_TIER3 = frozenset({(12, 11)})  # AKo
_OFFSUIT_TIER2 = frozenset({(12, 10), (11, 10)})  # AQo KQo
_OFFSUIT_TIER1 = frozenset({(12, 9), (11, 9), (10, 9), (9, 8)})  # AJo KJo QJo JTo


def preflop_tier(c1: int, c2: int) -> int:
    """Starting-hand strength 0 (junk) ~ 4 (premium)."""
    from ..core.cards import rank_of, suit_of

    r1, r2 = rank_of(c1), rank_of(c2)
    if r1 == r2:  # pairs
        if r1 >= 9:
            return 4  # JJ+
        if r1 == 8:
            return 3  # TT
        if r1 >= 4:
            return 2  # 66-99
        return 1  # 22-55
    hi, lo = max(r1, r2), min(r1, r2)
    key = (hi, lo)
    suited = suit_of(c1) == suit_of(c2)
    if suited:
        if key in _SUITED_TIER4:
            return 4
        if key in _SUITED_TIER3:
            return 3
        if key in _SUITED_TIER2:
            return 2
        if key in _SUITED_TIER1:
            return 1
    else:
        if key in _OFFSUIT_TIER3:
            return 3
        if key in _OFFSUIT_TIER2:
            return 2
        if key in _OFFSUIT_TIER1:
            return 1
    return 0


# ---------- styles and difficulties ----------

@dataclass(frozen=True)
class BotStyle:
    label: str
    tightness: float  # 0~1 (higher = tighter, enters fewer pots)
    aggression: float  # 0~1 (higher = raises more)
    bluff: float       # bluff frequency 0~1
    fold_to_raise: float  # tendency to fold facing a raise 0~1
    equity_sims: int      # Monte Carlo sims per postflop decision


DIFFICULTIES: dict[str, BotStyle] = {
    "easy": BotStyle("Easy", tightness=0.0, aggression=0.20, bluff=0.02,
                     fold_to_raise=0.75, equity_sims=100),
    "medium": BotStyle("Medium", tightness=0.5, aggression=0.40, bluff=0.08,
                       fold_to_raise=0.50, equity_sims=300),
    "hard": BotStyle("Hard", tightness=0.85, aggression=0.62, bluff=0.15,
                     fold_to_raise=0.35, equity_sims=600),
}


def position_factor(idx: int, hand) -> float:
    """Position factor 0 (first to act / worst) ~ 1 (last to act / best).

    Computed from the real acting order: the player's position share within
    this street's order. Preflop starts at UTG; postflop at the first active
    player left of the button.
    """
    if hand.street == 0:
        first = hand._first_to_act_preflop()
    else:
        first = hand._first_to_act_postflop()
    alive = [i for i, p in enumerate(hand.players)
             if not p.folded and p.stack > 0]
    if len(alive) <= 1:
        return 1.0
    order: list[int] = []
    j = first
    while len(order) < len(alive):
        if j in alive:
            order.append(j)
        j = (j + 1) % hand.n
    pos = order.index(idx) if idx in order else len(order) - 1
    return pos / (len(alive) - 1)


class Bot:
    """An AI with parameterized style."""

    def __init__(
        self,
        name: str,
        style: BotStyle | None = None,
        difficulty: str = "medium",
        rng: random.Random | None = None,
    ) -> None:
        self.name = name
        self.style = style or DIFFICULTIES[difficulty]
        self.rng = rng or random.Random()

    def act(self, idx: int, legal, hand) -> tuple:
        if hand.street == 0:
            return self._preflop(idx, legal, hand)
        return self._postflop(idx, legal, hand)

    # ---------- preflop ----------

    def _playable(self, tier: int, pos: float) -> bool:
        """Whether the hand is worth entering: tier + position + style tightness
        (facing-a-raise decisions are handled by fold_to_raise)."""
        threshold = 1.2 + self.style.tightness * 1.2
        if pos > 0.5:
            threshold -= 0.5
        return tier + 0.5 >= threshold

    def _preflop(self, idx: int, legal, hand) -> tuple:
        p = hand.players[idx]
        tier = preflop_tier(*p.hole)
        pos = position_factor(idx, hand)

        if legal.to_call <= 0:
            # Free to see cards (including the BB option)
            if self._playable(tier, pos):
                if legal.can_raise:
                    # Premium hands almost always raise; otherwise scale by aggression
                    prob = 0.95 if tier == 4 else self.style.aggression * 0.5
                    if self.rng.random() < prob:
                        return self._raise_action(legal, hand)
            return ("check",)

        # Facing a bet
        if not self._playable(tier, pos):
            # Occasional bluff-call, otherwise fold
            if self.rng.random() < self.style.bluff * 0.5:
                return ("call",)
            return ("fold",)
        # Playable hand facing a bet: non-premium hands may fold per fold_to_raise
        if tier < 4:
            fold_prob = self.style.fold_to_raise * (0.7 if tier < 3 else 0.2)
            if self.rng.random() < fold_prob:
                return ("fold",)
        # 3-bet: premium hands almost always; strong hands scale by aggression
        if legal.can_raise and (
            tier >= 4
            or (tier == 3 and self.rng.random() < self.style.aggression * 0.6)
        ):
            return self._raise_action(legal, hand)
        return ("call",)

    def _raise_action(self, legal, hand) -> tuple:
        """Sizes a raise/bet relative to the pot (0.5~1.5x, scaled by aggression).

        Real bets are typically a fraction of the pot; sizing from the stack
        would produce absurd overbets (many times the pot).
        """
        if not legal.can_raise:
            return ("call",)
        pot = hand.pot()
        fraction = 0.5 + self.rng.random() * 0.5          # 0.5 ~ 1.0x pot
        if self.style.aggression > 0.5:
            fraction += self.rng.random() * 0.5           # aggressive: up to 1.5x
        increment = int(pot * fraction)
        target = hand.current_bet + increment
        target = max(target, legal.min_raise_to)
        return ("raise_to", min(legal.max_raise_to, target))

    # ---------- postflop ----------

    def _postflop(self, idx: int, legal, hand) -> tuple:
        p = hand.players[idx]
        alive_opps = sum(
            1 for q in hand.players if not q.folded and q is not p
        )
        equity = monte_carlo(
            p.hole, [None] * alive_opps, board=hand.board,
            n_sims=self.style.equity_sims, rng=self.rng,
        )["win"]
        pot = hand.pot()

        if legal.to_call <= 0:
            # Free: value bet / semi-bluff continuation bet / bluff
            value_threshold = 0.52 + (1 - self.style.aggression) * 0.25
            if equity > value_threshold:
                if legal.can_raise:
                    return self._raise_action(legal, hand)
                return ("check",)
            if legal.can_raise and equity > 0.38 and (
                self.rng.random() < self.style.aggression * 0.5
            ):
                return self._raise_action(legal, hand)  # semi-bluff / continuation bet
            if legal.can_raise and self.rng.random() < self.style.bluff:
                return self._raise_action(legal, hand)
            return ("check",)

        pot_odds = legal.to_call / (pot + legal.to_call) if pot + legal.to_call else 1.0
        if equity >= pot_odds + 0.28 and legal.can_raise and (
            self.rng.random() < self.style.aggression
        ):
            return self._raise_action(legal, hand)
        if equity >= pot_odds - 0.05:
            return ("call",)
        if self.rng.random() < self.style.bluff * 0.3:
            return ("call",)
        return ("fold",)


class RandomBot:
    """Fully random bot (for tests / filler)."""

    def __init__(self, name: str, rng: random.Random | None = None) -> None:
        self.name = name
        self.rng = rng or random.Random()

    def act(self, idx: int, legal, hand) -> tuple:
        choices = [("fold",)]
        if legal.can_check:
            choices.append(("check",))
        if legal.to_call > 0:
            choices.append(("call",))
        if legal.can_raise:
            choices.append(("raise_to", legal.min_raise_to))
        return self.rng.choice(choices)
