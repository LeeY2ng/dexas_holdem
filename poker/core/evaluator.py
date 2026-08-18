"""Hand evaluation: find the best 5-card hand from 5~7 cards.

The result is a directly comparable tuple (category, key):
- category: 0..8, higher is stronger
- key: tiebreak sequence (ranks from high to low) within the same category

Compare two results by comparing the tuples directly (e.g. max(hand_a, hand_b)).
"""

from __future__ import annotations

from .cards import rank_of, suit_of

# Hand categories (higher is stronger)
HIGH_CARD = 0
PAIR = 1
TWO_PAIR = 2
TRIPS = 3
STRAIGHT = 4
FLUSH = 5
FULL_HOUSE = 6
QUADS = 7
STRAIGHT_FLUSH = 8

CATEGORY_NAMES = {
    STRAIGHT_FLUSH: "Straight Flush",
    QUADS: "Four of a Kind",
    FULL_HOUSE: "Full House",
    FLUSH: "Flush",
    STRAIGHT: "Straight",
    TRIPS: "Three of a Kind",
    TWO_PAIR: "Two Pair",
    PAIR: "One Pair",
    HIGH_CARD: "High Card",
}

_WHEEL = frozenset({12, 3, 2, 1, 0})  # A5432 wheel straight, ace counts as 1

Eval = tuple[int, tuple[int, ...]]


def _best_straight_high(uniq_ranks: set[int]) -> int | None:
    """Highest straight top-rank in the unique-rank set; None if no straight."""
    uniq = sorted(uniq_ranks, reverse=True)
    for i in range(len(uniq) - 4):
        if uniq[i] - uniq[i + 4] == 4:
            return uniq[i]
    if _WHEEL.issubset(uniq_ranks):
        return 3  # 5-high wheel straight, top card is 5 (only if no higher straight)
    return None


def evaluate(cards: list[int]) -> Eval:
    """Evaluates 5~7 cards and returns (category, key).

    key is the tiebreak sequence from high to low; tuples compare directly:
    - High Card / Flush: (5 ranks desc)
    - One Pair: (pair rank, 3 kickers desc)
    - Two Pair: (high pair, low pair, kicker)
    - Three of a Kind: (trip rank, 2 kickers desc)
    - Straight / Straight Flush: (top rank,)
    - Full House: (trip rank, pair rank)
    - Four of a Kind: (quad rank, kicker)
    """
    n = len(cards)
    if not (5 <= n <= 7):
        raise ValueError(f"evaluation needs 5~7 cards, got {n}")

    ranks = [rank_of(c) for c in cards]
    suits = [suit_of(c) for c in cards]

    # Rank counts: quads / trips / pairs
    counts: dict[int, int] = {}
    for r in ranks:
        counts[r] = counts.get(r, 0) + 1
    quads = sorted((r for r, c in counts.items() if c == 4), reverse=True)
    trips = sorted((r for r, c in counts.items() if c == 3), reverse=True)
    pairs = sorted((r for r, c in counts.items() if c == 2), reverse=True)

    # Flush: at least 5 cards of one suit
    suit_ranks: dict[int, list[int]] = {}
    for c in cards:
        suit_ranks.setdefault(suit_of(c), []).append(rank_of(c))
    flush_ranks: list[int] = []
    for sr in suit_ranks.values():
        if len(sr) >= 5:
            flush_ranks = sorted(sr, reverse=True)[:5]
            break

    if flush_ranks:
        sf_high = _best_straight_high(set(flush_ranks))
        if sf_high is not None:
            return (STRAIGHT_FLUSH, (sf_high,))
        return (FLUSH, tuple(flush_ranks))

    uniq = set(ranks)
    straight_high = _best_straight_high(uniq)

    if quads:
        kicker = max(r for r in uniq if r != quads[0])
        return (QUADS, (quads[0], kicker))

    if trips and pairs:
        return (FULL_HOUSE, (trips[0], pairs[0]))
    if len(trips) >= 2:  # e.g. 777 888 + 1: bigger trips + smaller trips as pair
        return (FULL_HOUSE, (trips[0], trips[1]))

    if straight_high is not None:
        return (STRAIGHT, (straight_high,))

    if trips:
        kickers = sorted((r for r in uniq if r != trips[0]), reverse=True)[:2]
        return (TRIPS, (trips[0], *kickers))

    if len(pairs) >= 2:
        kicker = max(r for r in uniq if r not in (pairs[0], pairs[1]))
        return (TWO_PAIR, (pairs[0], pairs[1], kicker))

    if pairs:
        kickers = sorted((r for r in uniq if r != pairs[0]), reverse=True)[:3]
        return (PAIR, (pairs[0], *kickers))

    return (HIGH_CARD, tuple(sorted(uniq, reverse=True)[:5]))


def hand_name(eval_result: Eval) -> str:
    """Category name in English (e.g. 'Two Pair')."""
    return CATEGORY_NAMES.get(eval_result[0], "?")
