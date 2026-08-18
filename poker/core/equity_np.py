"""NumPy vectorized batch hand evaluation and Monte Carlo equity (v0.3).

Core: `eval_batch_np` evaluates N 7-card hands at once, returning directly
comparable integer scores (4-bit category + five 4-bit tiebreak ranks, 24 bits
total, fits in int32).

Performance: ~0.1s for 100k hands, 2~3 orders of magnitude faster than pure
Python.
"""

from __future__ import annotations

import numpy as np

# The 10 straight patterns (including the A2345 wheel), ordered by top rank
_STRAIGHT_SETS = [
    {12, 0, 1, 2, 3},   # A2345 (top 5)
    {0, 1, 2, 3, 4},    # 23456
    {1, 2, 3, 4, 5},
    {2, 3, 4, 5, 6},
    {3, 4, 5, 6, 7},
    {4, 5, 6, 7, 8},
    {5, 6, 7, 8, 9},
    {6, 7, 8, 9, 10},
    {7, 8, 9, 10, 11},
    {8, 9, 10, 11, 12},  # TJQKA (top A)
]
_STRAIGHT_HIGHS = np.array([3, 4, 5, 6, 7, 8, 9, 10, 11, 12], dtype=np.int32)
_STRAIGHT_PATTERNS = np.array(
    [[r in s for r in range(13)] for s in _STRAIGHT_SETS], dtype=bool
)  # (10, 13)
_RANKS = np.arange(13)
_RANK_BITS = (1 << _RANKS).astype(np.int32)  # one bit per rank
_STRAIGHT_BITS = (_STRAIGHT_PATTERNS * _RANK_BITS[None, :]).sum(axis=1)  # (10,) bit masks

# Hand categories (same as evaluator.py)
_HIGH, _PAIR, _TWO_PAIR, _TRIPS, _STRAIGHT, _FLUSH, _FULL_HOUSE, _QUADS, _SF = range(9)


def _top_k(allowed: np.ndarray, k: int) -> np.ndarray:
    """Top k ranks (desc) per row from an (N,13) boolean mask; pads with -1."""
    scores = np.where(allowed, _RANKS[None, :], -1)
    s = np.sort(scores, axis=1)[:, ::-1]
    return s[:, :k]


def _pad5(arr: np.ndarray) -> np.ndarray:
    """(N, c) -> (N, 5), zero-padded at the end."""
    if arr.shape[1] == 5:
        return arr
    return np.concatenate(
        [arr, np.zeros((arr.shape[0], 5 - arr.shape[1]), dtype=arr.dtype)], axis=1
    )


def eval_batch_np(cards: np.ndarray) -> np.ndarray:
    """cards: (N, 7) array of card codes. Returns (N,) int32 comparable scores.

    Score encoding: category(4 bits) | k1(4) | k2(4) | k3(4) | k4(4) | k5(4).
    """
    cards = np.asarray(cards, dtype=np.int32)
    n = cards.shape[0]
    ranks = cards % 13        # (N, 7)
    suits = cards // 13       # (N, 7)
    rows = np.arange(n)[:, None]

    # Rank counts (N, 13)
    counts = (ranks[:, :, None] == _RANKS[None, None, :]).sum(axis=1)
    pair_mask = counts == 2
    trip_mask = counts == 3
    quad_mask = counts == 4
    n_pairs = pair_mask.sum(axis=1)
    n_trips = trip_mask.sum(axis=1)

    pair_sorted = np.sort(np.where(pair_mask, _RANKS[None, :], -1), axis=1)[:, ::-1]
    trip_sorted = np.sort(np.where(trip_mask, _RANKS[None, :], -1), axis=1)[:, ::-1]
    quad_rank = np.where(quad_mask.any(axis=1), (quad_mask * _RANKS[None, :]).max(axis=1), -1)

    # Straight: rank bitmask matched bitwise against the 10 patterns ((N,10) vs (N,10,13))
    mask = np.zeros((n, 13), dtype=bool)
    mask[rows, ranks] = True
    bits = (mask * _RANK_BITS[None, :]).sum(axis=1)  # (N,) 13-bit mask
    straight_hit = (bits[:, None] & _STRAIGHT_BITS[None, :]) == _STRAIGHT_BITS[None, :]
    has_straight = straight_hit.any(axis=1)
    straight_high = np.where(straight_hit, _STRAIGHT_HIGHS[None, :], -1).max(axis=1)

    # Flush (at least 5 cards of one suit)
    suit_counts = (suits[:, :, None] == np.arange(4)[None, None, :]).sum(axis=1)
    flush_ok = suit_counts.max(axis=1) >= 5
    flush_suit = suit_counts.argmax(axis=1)
    flush_ranks = np.where(suits == flush_suit[:, None], ranks, -1)
    flush_top5 = np.sort(flush_ranks, axis=1)[:, ::-1][:, :5]

    # Straight flush: straight within the flush suit
    mask_flush = np.zeros((n, 13), dtype=bool)
    flush_ranks_clip = np.maximum(flush_ranks, 0)
    mask_flush[rows, flush_ranks_clip] = True
    mask_flush &= (flush_ranks >= 0).any(axis=1)[:, None]
    flush_bits = (mask_flush * _RANK_BITS[None, :]).sum(axis=1)
    sf_hit = (flush_bits[:, None] & _STRAIGHT_BITS[None, :]) == _STRAIGHT_BITS[None, :]
    has_sf = sf_hit.any(axis=1) & flush_ok
    sf_high = np.where(sf_hit, _STRAIGHT_HIGHS[None, :], -1).max(axis=1)

    # Category (assign low to high; later assignments overwrite)
    cat = np.zeros(n, dtype=np.int32)
    cat[n_pairs == 1] = _PAIR
    cat[n_pairs >= 2] = _TWO_PAIR
    cat[n_trips >= 1] = _TRIPS
    cat[has_straight & ~flush_ok] = _STRAIGHT
    cat[flush_ok & ~has_sf] = _FLUSH
    fh_ok = ((n_trips >= 1) & (n_pairs >= 1)) | (n_trips >= 2)
    cat[fh_ok] = _FULL_HOUSE
    cat[quad_rank >= 0] = _QUADS
    cat[has_sf] = _SF

    # Tiebreak key (N, 5), filled per category
    k = np.zeros((n, 5), dtype=np.int32)
    # High card / straight / flush / straight flush
    k[cat == _HIGH] = _top_k(counts > 0, 5)[cat == _HIGH]
    k[cat == _STRAIGHT] = _pad5(straight_high[cat == _STRAIGHT, None])
    k[cat == _FLUSH] = flush_top5[cat == _FLUSH]
    k[cat == _SF] = _pad5(sf_high[cat == _SF, None])
    # One pair: pair + 3 kickers
    sel = cat == _PAIR
    if sel.any():
        cs = counts[sel]
        pr = pair_sorted[sel, 0]
        kick = _top_k((cs > 0) & (_RANKS[None, :] != pr[:, None]), 3)
        k[sel] = _pad5(np.concatenate([pr[:, None], kick], axis=1))
    # Two pair: high pair + low pair + kicker
    sel = cat == _TWO_PAIR
    if sel.any():
        cs = counts[sel]
        hi = pair_sorted[sel, 0]
        lo = pair_sorted[sel, 1]
        used = (cs > 0) & (_RANKS[None, :] != hi[:, None]) & (_RANKS[None, :] != lo[:, None])
        kick = _top_k(used, 1)
        k[sel] = _pad5(np.concatenate([hi[:, None], lo[:, None], kick], axis=1))
    # Three of a kind: trip + 2 kickers
    sel = cat == _TRIPS
    if sel.any():
        cs = counts[sel]
        tr = trip_sorted[sel, 0]
        kick = _top_k((cs > 0) & (_RANKS[None, :] != tr[:, None]), 2)
        k[sel] = _pad5(np.concatenate([tr[:, None], kick], axis=1))
    # Full house: trip + pair (with two trips, the smaller trip is the pair)
    sel = cat == _FULL_HOUSE
    if sel.any():
        tr = trip_sorted[sel, 0]
        pr = np.where(n_pairs[sel] >= 1, pair_sorted[sel, 0], trip_sorted[sel, 1])
        k[sel] = _pad5(np.concatenate([tr[:, None], pr[:, None]], axis=1))
    # Four of a kind: quad + kicker
    sel = cat == _QUADS
    if sel.any():
        cs = counts[sel]
        qr = quad_rank[sel]
        kick = _top_k((cs > 0) & (_RANKS[None, :] != qr[:, None]), 1)
        k[sel] = _pad5(np.concatenate([qr[:, None], kick], axis=1))

    return (cat << 20) | (k[:, 0] << 16) | (k[:, 1] << 12) | (k[:, 2] << 8) | (k[:, 3] << 4) | k[:, 4]


def monte_carlo_np(
    hero: list[int],
    opponents: list[list[int] | None],
    board: list[int] | None = None,
    n_sims: int = 100_000,
    rng: np.random.Generator | None = None,
) -> dict[str, float]:
    """NumPy-vectorized Monte Carlo. Opponents: exact 2 cards or None (random).

    Returns {'win', 'tie', 'lose'}.
    """
    from .cards import cards_set

    board = board or []
    hero_a = np.asarray(hero, dtype=np.int32)
    board_a = np.asarray(board, dtype=np.int32)
    rng = rng or np.random.default_rng()

    fixed = set(hero) | set(board)
    for opp in opponents:
        if opp is not None:
            fixed.update(opp)
    cards_set(list(fixed))
    deck = np.array([c for c in range(52) if c not in fixed], dtype=np.int32)

    n_rand_opps = sum(1 for o in opponents if o is None)
    need_rand = n_rand_opps * 2 + (5 - len(board))

    # One shuffled deck per sim; take the first need_rand cards
    perms = rng.permuted(np.tile(deck, (n_sims, 1)), axis=1)[:, :need_rand]

    hero_cards = np.tile(hero_a, (n_sims, 1))
    board_full = np.concatenate(
        [np.tile(board_a, (n_sims, 1)), perms[:, n_rand_opps * 2:]], axis=1
    )
    hero_score = eval_batch_np(np.concatenate([hero_cards, board_full], axis=1))

    opp_scores = np.zeros((n_sims, len(opponents)), dtype=np.int32)
    pos = 0
    for j, opp in enumerate(opponents):
        if opp is None:
            opp_cards = perms[:, pos:pos + 2]
            pos += 2
        else:
            opp_cards = np.tile(np.asarray(opp, dtype=np.int32), (n_sims, 1))
        opp_scores[:, j] = eval_batch_np(np.concatenate([opp_cards, board_full], axis=1))

    win = np.all(hero_score[:, None] > opp_scores, axis=1).sum()
    lose = np.any(hero_score[:, None] < opp_scores, axis=1).sum()
    tie = n_sims - win - lose
    return {"win": win / n_sims, "tie": tie / n_sims, "lose": lose / n_sims}
