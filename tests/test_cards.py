"""Cards module tests."""

import random

import pytest

from poker.core.cards import (
    CardError,
    DECK_SIZE,
    cards_set,
    card_str,
    deal,
    make_card,
    new_deck,
    parse_card,
    rank_of,
    shuffle,
    suit_of,
)


def test_deck_has_52_unique_cards():
    deck = new_deck()
    assert len(deck) == DECK_SIZE
    assert len(set(deck)) == DECK_SIZE


def test_card_encoding_roundtrip():
    for card in range(DECK_SIZE):
        assert make_card(rank_of(card), suit_of(card)) == card


def test_card_str_known_values():
    assert card_str(make_card(12, 0)) == "As"
    assert card_str(make_card(0, 0)) == "2s"
    assert card_str(make_card(8, 2)) == "Td"


def test_parse_card():
    assert parse_card("As") == make_card(12, 0)
    assert parse_card("th") == make_card(8, 1)
    assert parse_card("2C") == make_card(0, 3)
    assert card_str(parse_card("Kh")) == "Kh"


def test_parse_card_errors():
    for bad in ("", "A", "Axx", "1s", "Zz", "AA"):
        with pytest.raises(CardError):
            parse_card(bad)


def test_shuffle_seeded_deterministic():
    d1, d2 = new_deck(), new_deck()
    rng1, rng2 = random.Random(42), random.Random(42)
    shuffle(d1, rng1)
    shuffle(d2, rng2)
    assert d1 == d2
    assert d1 != new_deck()


def test_deal_removes_from_deck():
    deck = new_deck()
    cards = deal(deck, 3)
    assert len(cards) == 3
    assert len(deck) == DECK_SIZE - 3
    assert set(cards).isdisjoint(deck)


def test_deal_too_many_raises():
    deck = new_deck()
    with pytest.raises(CardError):
        deal(deck, 53)


def test_cards_set_detects_duplicates():
    with pytest.raises(CardError):
        cards_set([0, 0, 1])
    assert cards_set([0, 1, 2]) == {0, 1, 2}
