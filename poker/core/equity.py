"""Equity computation via Monte Carlo simulation.

v0.1/0.2: pure Python implementation for correctness.
v0.3: numpy vectorization (equity_np.py) for large simulations without range
      opponents; range opponents (RangeSpec) use the pure-Python sequential
      deal to avoid card conflicts.

Opponent descriptions (elements of the `opponents` list):
- None: two random cards
- [c1, c2]: two exact cards
- RangeSpec(combos): sample uniformly from the range combos (re-sampled per sim)

Result: {'win', 'tie', 'lose'} (hero's win/tie/lose ratios).
"""

from __future__ import annotations

import random

from .cards import CardError, cards_set
from .evaluator import evaluate
from .range import RangeSpec


def _validate(hero: list[int], opponents: list, board: list[int]) -> None:
    """Validates inputs: hero has 2 cards, board 0/3/4/5 cards, no duplicates."""
    if len(hero) != 2:
        raise CardError(f"hero must have exactly 2 cards, got {len(hero)}")
    if len(board) not in (0, 3, 4, 5):
        raise CardError(f"board must be 0/3/4/5 cards, got {len(board)}")
    all_known = list(hero) + list(board)
    for opp in opponents:
        if opp is None or isinstance(opp, RangeSpec):
            continue
        if len(opp) != 2:
            raise CardError(f"opponent hand must have exactly 2 cards, got {len(opp)}")
        all_known.extend(opp)
    cards_set(all_known)


def monte_carlo(
    hero: list[int],
    opponents: list,
    board: list[int] | None = None,
    n_sims: int = 10_000,
    rng: random.Random | None = None,
) -> dict[str, float]:
    """Estimates hero's win rate via Monte Carlo (supports None/exact/RangeSpec)."""
    board = board or []
    _validate(hero, opponents, board)
    rng = rng or random.Random()

    fixed = set(hero) | set(board)
    for opp in opponents:
        if opp is not None and not isinstance(opp, RangeSpec):
            fixed.update(opp)
    remaining = [c for c in range(52) if c not in fixed]

    win = tie = lose = 0
    for _ in range(n_sims):
        used = set(fixed)
        opp_cards_list: list[list[int]] = []
        for opp in opponents:
            if opp is None:
                avail = [c for c in remaining if c not in used]
                two = rng.sample(avail, 2)
            elif isinstance(opp, RangeSpec):
                candidates = [
                    c for c in opp.combos
                    if c[0] not in used and c[1] not in used
                ]
                if not candidates:
                    raise CardError("range conflicts with all known cards (too narrow)")
                two = list(rng.choice(candidates))
            else:
                two = list(opp)
            used.update(two)
            opp_cards_list.append(two)

        board_full = list(board)
        avail = [c for c in remaining if c not in used]
        board_full.extend(rng.sample(avail, 5 - len(board)))

        hero_eval = evaluate(hero + board_full)
        best_opp = max(evaluate(oc + board_full) for oc in opp_cards_list)
        if hero_eval > best_opp:
            win += 1
        elif hero_eval == best_opp:
            tie += 1
        else:
            lose += 1

    total = win + tie + lose
    return {
        "win": win / total,
        "tie": tie / total,
        "lose": lose / total,
    }


def heads_up_preflop_winrate(
    hero: list[int], n_sims: int = 10_000, rng: random.Random | None = None
) -> float:
    """Heads-up preflop win rate (opponent dealt two random cards)."""
    return monte_carlo(hero, [None], n_sims=n_sims, rng=rng)["win"]


# Classic heads-up preflop win-rate references (win only, excluding ties;
# calibrated with 1M numpy simulations)
REFERENCE_WINRATES = {
    "AA": 0.849,
    "KK": 0.821,
    "QQ": 0.796,
    "AKs": 0.662,
    "AKo": 0.645,
    "72o": 0.317,
}
