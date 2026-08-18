"""Card representation and deck operations.

Card encoding: integers 0..51.
- rank = card % 13, 0=2, 1=3, ..., 8=T, 9=J, 10=Q, 11=K, 12=A
- suit = card // 13, 0=s (spades), 1=h (hearts), 2=d (diamonds), 3=c (clubs)

NOTE: no suit glyphs (spades/hearts/diamonds/clubs symbols) here — they are
display-only and live in the CLI layer, where Rich handles their (sometimes
double-width) terminal rendering.
"""

from __future__ import annotations

import random

RANK_NAMES = "23456789TJQKA"
SUIT_NAMES = "shdc"

RANK_RANKS = {name: i for i, name in enumerate(RANK_NAMES)}  # "2"->0 ... "A"->12
SUIT_RANKS = {name: i for i, name in enumerate(SUIT_NAMES)}

NUM_RANKS = 13
NUM_SUITS = 4
DECK_SIZE = 52


class CardError(ValueError):
    """Invalid card code or card string."""


def make_card(rank: int, suit: int) -> int:
    """rank: 0..12 (2..A), suit: 0..3. Returns a card code 0..51."""
    if not (0 <= rank < NUM_RANKS and 0 <= suit < NUM_SUITS):
        raise CardError(f"invalid card: rank={rank}, suit={suit}")
    return suit * NUM_RANKS + rank


def rank_of(card: int) -> int:
    """Returns the rank 0..12 (2..A)."""
    return card % NUM_RANKS


def suit_of(card: int) -> int:
    """Returns the suit 0..3 (s/h/d/c)."""
    return card // NUM_RANKS


def card_str(card: int) -> str:
    """e.g. make_card(12, 0) -> "As"."""
    if not (0 <= card < DECK_SIZE):
        raise CardError(f"invalid card code: {card}")
    return RANK_NAMES[rank_of(card)] + SUIT_NAMES[suit_of(card)]


def parse_card(text: str) -> int:
    """Parses "As", "Th", "2c", etc. (case-insensitive)."""
    s = text.strip()
    if len(s) != 2:
        raise CardError(f"cannot parse card: {text!r}")
    rank_ch, suit_ch = s[0].upper(), s[1].lower()
    if rank_ch not in RANK_RANKS or suit_ch not in SUIT_RANKS:
        raise CardError(f"cannot parse card: {text!r}")
    return make_card(RANK_RANKS[rank_ch], SUIT_RANKS[suit_ch])


def cards_str(cards: list[int]) -> str:
    return " ".join(card_str(c) for c in cards)


def new_deck() -> list[int]:
    """Creates a new ordered 52-card deck."""
    return list(range(DECK_SIZE))


def shuffle(deck: list[int], rng: random.Random | None = None) -> None:
    """Fisher-Yates shuffle in place. Pass an rng for reproducible results."""
    (rng or random).shuffle(deck)


def deal(deck: list[int], n: int) -> list[int]:
    """Deals n cards from the top of the deck and removes them from it."""
    if n > len(deck):
        raise CardError(f"not enough cards: need {n}, only {len(deck)} left")
    cards, deck[:] = deck[:n], deck[n:]
    return cards


def cards_set(cards: list[int]) -> set[int]:
    """Validates that there are no duplicate cards and returns a set."""
    s = set(cards)
    if len(s) != len(cards):
        raise CardError("duplicate cards")
    return s
