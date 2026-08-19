"""AI opponents: parameterized styles + position awareness + difficulties.

- BotStyle: tightness (how often to enter pots), aggression, bluff frequency,
  fold-to-raise tendency
- Difficulty presets: easy / medium / hard, each a set of style parameters
- Preflop: starting-hand tiering (tier 0~4) + position decides whether to enter/raise
- Postflop: on-the-fly Monte Carlo equity vs pot odds

All strategy knobs live in the named constants below (or in BotStyle) so the
behavior can be tuned without hunting through the logic.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from ..core.equity import monte_carlo

# ================= strategy constants =================

# --- preflop pair tier boundaries (rank values) ---
PAIR_PREMIUM_MIN_RANK = 9    # JJ+ are tier 4
PAIR_STRONG_RANK = 8         # TT is tier 3
PAIR_PLAYABLE_MIN_RANK = 4   # 66-99 are tier 2

# --- playability (whether to enter a pot) ---
OPEN_THRESHOLD_BASE = 1.2        # base tier threshold before tightness
OPEN_TIGHTNESS_WEIGHT = 1.2      # how much tightness raises the threshold
POSITION_LATE_BONUS = 0.5        # threshold discount for late position (pos > 0.5)
TIER_MARGIN = 0.5                # margin added to tier when comparing to the threshold

# --- preflop action probabilities ---
PREMIUM_RAISE_PROB = 0.95        # tier-4 hands raise with this probability
AGGRESSION_RAISE_SCALE = 0.5     # non-premium open-raise prob = aggression * this
BLUFF_CALL_PROB_SCALE = 0.5      # bluff-call prob when unplayable = bluff * this
FOLD_MARGINAL_WEAK = 0.7         # fold prob weight for tier < 3 facing a bet
FOLD_MARGINAL_STRONG = 0.2       # fold prob weight for tier 3 facing a bet
THREE_BET_STRONG_SCALE = 0.6     # tier-3 3-bet prob = aggression * this

# --- bet sizing (fractions of the pot) ---
BET_POT_MIN = 0.5                # lowest bet size: 0.5x pot
BET_POT_RANDOM = 0.5             # random extra: 0..0.5x pot
AGGRESSIVE_BET_EXTRA = 0.5       # extra 0..0.5x pot for aggressive styles

# --- postflop thresholds ---
VALUE_THRESHOLD_BASE = 0.52      # value-bet equity base
VALUE_AGGRESSION_WEIGHT = 0.25   # value threshold shrinks with aggression
SEMI_BLUFF_MIN_EQUITY = 0.38     # semi-bluff / c-bet equity floor
SEMI_BLUFF_PROB_SCALE = 0.5      # semi-bluff prob = aggression * this
RAISE_EQUITY_EDGE = 0.28         # equity must exceed pot odds by this to raise
CALL_POT_ODDS_MARGIN = 0.05      # call if equity >= pot odds - this
BLUFF_CALL_POSTFLOP = 0.3        # bluff-call prob facing a bet = bluff * this


# ================= starting-hand tiers =================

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
        if r1 >= PAIR_PREMIUM_MIN_RANK:
            return 4  # JJ+
        if r1 == PAIR_STRONG_RANK:
            return 3  # TT
        if r1 >= PAIR_PLAYABLE_MIN_RANK:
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


# ================= styles and difficulties =================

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
        threshold = OPEN_THRESHOLD_BASE + self.style.tightness * OPEN_TIGHTNESS_WEIGHT
        if pos > 0.5:
            threshold -= POSITION_LATE_BONUS
        return tier + TIER_MARGIN >= threshold

    def _preflop(self, idx: int, legal, hand) -> tuple:
        p = hand.players[idx]
        tier = preflop_tier(*p.hole)
        pos = position_factor(idx, hand)

        if legal.to_call <= 0:
            # Free to see cards (including the BB option)
            if self._playable(tier, pos):
                if legal.can_raise:
                    # Premium hands almost always raise; otherwise scale by aggression
                    prob = PREMIUM_RAISE_PROB if tier == 4 else (
                        self.style.aggression * AGGRESSION_RAISE_SCALE
                    )
                    if self.rng.random() < prob:
                        return self._raise_action(legal, hand)
            return ("check",)

        # Facing a bet
        if not self._playable(tier, pos):
            # Occasional bluff-call, otherwise fold
            if self.rng.random() < self.style.bluff * BLUFF_CALL_PROB_SCALE:
                return ("call",)
            return ("fold",)
        # Playable hand facing a bet: non-premium hands may fold per fold_to_raise
        if tier < 4:
            fold_weight = FOLD_MARGINAL_WEAK if tier < 3 else FOLD_MARGINAL_STRONG
            if self.rng.random() < self.style.fold_to_raise * fold_weight:
                return ("fold",)
        # 3-bet: premium hands almost always; strong hands scale by aggression
        if legal.can_raise and (
            tier >= 4
            or (tier == 3 and self.rng.random() < self.style.aggression * THREE_BET_STRONG_SCALE)
        ):
            return self._raise_action(legal, hand)
        return ("call",)

    def _raise_action(self, legal, hand) -> tuple:
        """Sizes a raise/bet relative to the pot.

        Real bets are typically a fraction of the pot; sizing from the stack
        would produce absurd overbets (many times the pot).
        """
        if not legal.can_raise:
            return ("call",)
        pot = hand.pot()
        fraction = BET_POT_MIN + self.rng.random() * BET_POT_RANDOM  # 0.5~1.0x pot
        if self.style.aggression > 0.5:
            fraction += self.rng.random() * AGGRESSIVE_BET_EXTRA     # up to 1.5x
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
            value_threshold = (
                VALUE_THRESHOLD_BASE
                + (1 - self.style.aggression) * VALUE_AGGRESSION_WEIGHT
            )
            if equity > value_threshold:
                if legal.can_raise:
                    return self._raise_action(legal, hand)
                return ("check",)
            if legal.can_raise and equity > SEMI_BLUFF_MIN_EQUITY and (
                self.rng.random() < self.style.aggression * SEMI_BLUFF_PROB_SCALE
            ):
                return self._raise_action(legal, hand)  # semi-bluff / continuation bet
            if legal.can_raise and self.rng.random() < self.style.bluff:
                return self._raise_action(legal, hand)
            return ("check",)

        pot_odds = legal.to_call / (pot + legal.to_call) if pot + legal.to_call else 1.0
        if equity >= pot_odds + RAISE_EQUITY_EDGE and legal.can_raise and (
            self.rng.random() < self.style.aggression
        ):
            return self._raise_action(legal, hand)
        if equity >= pot_odds - CALL_POT_ODDS_MARGIN:
            return ("call",)
        if self.rng.random() < self.style.bluff * BLUFF_CALL_POSTFLOP:
            return ("call",)
        return ("fold",)


class RandomBot:
    """Fully random bot (for tests / filler)."""

    def __init__(self, name: str, rng: random.Random | None = None) -> None:
        self.name = name
        self.rng = rng or random.Random()

    def act(self, idx: int, legal, hand) -> tuple:
        choices: list[tuple[str, ...]] = [("fold",)]
        if legal.can_check:
            choices.append(("check",))
        if legal.to_call > 0:
            choices.append(("call",))
        if legal.can_raise:
            choices.append(("raise_to", legal.min_raise_to))
        return self.rng.choice(choices)
