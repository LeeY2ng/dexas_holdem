"""Starting-hand range parsing: expand a textual range into concrete combos.

Supported syntax (comma-separated, mixable):
- "random" / "*" / "any": all 1326 combos
- "QQ": a pair; "22-55": a pair range; "QQ+": pairs from QQ up
- "AKs": suited; "AKo": offsuit; "AK": any AK; "AJs+": suited from AJ up
- "AsKd" or "As Kd": two exact cards
- Example: "AKs, QQ, 22-55"
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

from .cards import RANK_RANKS, SUIT_RANKS, make_card, parse_card

_SUITS = range(4)
_RANK_LETTERS = "23456789TJQKA"


class RangeError(ValueError):
    """Range syntax error."""


@dataclass(frozen=True)
class RangeSpec:
    """Concrete two-card combos of a range (each entry is (c1, c2) card codes)."""

    combos: tuple[tuple[int, int], ...]


def _rank(ch: str) -> int:
    if ch not in RANK_RANKS:
        raise RangeError(f"invalid rank: {ch!r}")
    return RANK_RANKS[ch]


def _pair_combos(rank: int) -> list[tuple[int, int]]:
    return [
        (make_card(rank, s1), make_card(rank, s2))
        for s1, s2 in combinations(_SUITS, 2)
    ]


def _suited_combos(r1: int, r2: int) -> list[tuple[int, int]]:
    return [(make_card(r1, s), make_card(r2, s)) for s in _SUITS]


def _offsuit_combos(r1: int, r2: int) -> list[tuple[int, int]]:
    return [
        (make_card(r1, s1), make_card(r2, s2))
        for s1 in _SUITS
        for s2 in _SUITS
        if s1 != s2
    ]


def _normalize(r1: int, r2: int) -> tuple[int, int]:
    return (max(r1, r2), min(r1, r2))


def parse_token(token: str) -> list[tuple[int, int]]:
    """Parses a single range token into a combo list (not deduplicated)."""
    t = token.strip().replace(" ", "").upper()
    if not t:
        raise RangeError("empty token")
    if t in ("RANDOM", "*", "ANY", "ANY2"):
        return list(combinations(range(52), 2))

    # Plus notation: "QQ+" (pairs from QQ up) / "AJs+" (high card fixed,
    # low card rises to high-1)
    if t.endswith("+"):
        base = t[:-1]
        if len(base) == 2 and base[0] == base[1]:
            r_lo = _rank(base[0])
            combos: list[tuple[int, int]] = []
            for r in range(r_lo, 13):
                combos.extend(_pair_combos(r))
            return combos
        if len(base) in (2, 3) and base[0] in RANK_RANKS and base[1] in RANK_RANKS:
            hi, lo = _normalize(_rank(base[0]), _rank(base[1]))
            if hi == lo:
                raise RangeError(f"pair plus must be written {base[0]}{base[0]}+: {token!r}")
            suited: bool | None = None
            if len(base) == 3:
                suited = {"S": True, "O": False}.get(base[2])
                if suited is None:
                    raise RangeError(f"unknown suffix: {token!r}")
            combos = []
            for z in range(lo, hi):  # low card rises from lo to hi-1
                if suited is not False:
                    combos.extend(_suited_combos(hi, z))
                if suited is not True:
                    combos.extend(_offsuit_combos(hi, z))
            return combos
        raise RangeError(f"cannot parse plus range: {token!r}")

    # Two exact cards: "AsKd" (positions 2 and 4 are suits, case-insensitive)
    if (
        len(t) == 4
        and t[1].lower() in SUIT_RANKS
        and t[3].lower() in SUIT_RANKS
    ):
        return [(parse_card(t[0:2]), parse_card(t[2:4]))]

    # Pair range: "22-55" (also accepts "2-5")
    if "-" in t:
        left, right = t.split("-", 1)
        if not left or not right:
            raise RangeError(f"cannot parse range: {token!r}")
        if len(set(left)) != 1 or len(set(right)) != 1:
            raise RangeError(f"range ends must be single ranks: {token!r}")
        r_lo, r_hi = _rank(left[0]), _rank(right[0])
        if r_lo > r_hi:
            raise RangeError(f"range start is above end: {token!r}")
        combos: list[tuple[int, int]] = []
        for r in range(r_lo, r_hi + 1):
            combos.extend(_pair_combos(r))
        return combos

    # Pair: "QQ"
    if len(t) == 2 and t[0] == t[1]:
        return _pair_combos(_rank(t[0]))

    # "AKs" / "AKo" / "AK" (two different ranks)
    if len(t) in (2, 3) and t[0] in RANK_RANKS and t[1] in RANK_RANKS:
        r1, r2 = _normalize(_rank(t[0]), _rank(t[1]))
        if r1 == r2:
            raise RangeError(f"pairs must be written {t[0]}{t[0]}: {token!r}")
        if len(t) == 2:
            return _suited_combos(r1, r2) + _offsuit_combos(r1, r2)
        if t[2] == "S":
            return _suited_combos(r1, r2)
        if t[2] == "O":
            return _offsuit_combos(r1, r2)
        raise RangeError(f"unknown suffix: {token!r}")

    raise RangeError(f"cannot parse range: {token!r}")


def parse_hand_range(spec: str) -> RangeSpec:
    """Parses a full range description (comma-separated tokens), deduplicated."""
    seen: set[tuple[int, int]] = set()
    for part in spec.replace("，", ",").split(","):
        for combo in parse_token(part):
            a, b = combo
            key = (a, b) if a < b else (b, a)
            seen.add(key)
    if not seen:
        raise RangeError(f"empty range: {spec!r}")
    return RangeSpec(tuple(seen))
