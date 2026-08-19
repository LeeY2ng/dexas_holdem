"""`poker odds`: win-rate calculator (v0.3).

Interactively takes the hero hand, opponents (exact cards/range/random), and the
board, then prints win/tie/lose ratios. With range opponents it uses pure-Python
sequential dealing (default 20k sims); otherwise numpy vectorization (default
100k sims, near-instant).
"""

from __future__ import annotations

import random

from ..core.cards import CardError, cards_str, parse_card
from ..core.equity import monte_carlo
from ..core.range import RangeSpec, parse_hand_range

_RANDOM_KEYWORDS = {"random", "*", "any"}


def _parse_exact(text: str) -> list[int] | None:
    """Tries to parse two exact cards ("As Kd" or "AsKd"). None on failure."""
    t = text.strip()
    tokens = t.split()
    if len(tokens) == 2:
        try:
            return [parse_card(tokens[0]), parse_card(tokens[1])]
        except CardError:
            return None
    compact = t.replace(" ", "")
    if (
        len(compact) == 4
        and compact[1].lower() in "shdc"
        and compact[3].lower() in "shdc"
    ):
        try:
            return [parse_card(compact[0:2]), parse_card(compact[2:4])]
        except CardError:
            return None
    return None


def parse_opponent(text: str) -> None | list[int] | RangeSpec:
    """Parses an opponent input into None (random) / exact cards / range."""
    t = text.strip()
    if t.lower() in _RANDOM_KEYWORDS:
        return None
    exact = _parse_exact(t)
    if exact is not None:
        return exact
    return parse_hand_range(t)


def _exact_opponents(
    opponents: list[None | list[int] | RangeSpec],
) -> list[list[int] | None]:
    """Exact-card opponents for the numpy path (ranges handled elsewhere)."""
    return [None if o is None else list(o) for o in opponents
            if not isinstance(o, RangeSpec)]


def parse_cards_list(text: str) -> list[int]:
    """Parses a whitespace-separated card list (hero / board)."""
    cards = [parse_card(tok) for tok in text.split()]
    if not cards:
        raise CardError("no cards entered")
    return cards


def _fmt_pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _opp_desc(o) -> str:
    if o is None:
        return "random"
    if isinstance(o, RangeSpec):
        return f"range({len(o.combos)} combos)"
    return cards_str(o)


def run_odds(
    hero_text: str,
    opp_texts: list[str],
    board_text: str,
    sims: int | None = None,
    verbose: bool = True,
) -> dict[str, float]:
    """Runs the win-rate calculation. opp_texts are textual opponent descriptions."""
    hero = parse_cards_list(hero_text)
    if len(hero) != 2:
        raise CardError(f"hero must have exactly 2 cards, got {len(hero)}")
    opponents = [parse_opponent(t) for t in opp_texts]
    board = parse_cards_list(board_text) if board_text.strip() else []
    if len(board) not in (0, 3, 4, 5):
        raise CardError(f"board must be 0/3/4/5 cards, got {len(board)}")

    has_range = any(isinstance(o, RangeSpec) for o in opponents)
    if sims is None:
        sims = 20_000 if has_range else 100_000

    if has_range:
        result = monte_carlo(hero, opponents, board, n_sims=sims)
    else:
        from ..core.equity_np import monte_carlo_np

        result = monte_carlo_np(
            hero,
            _exact_opponents(opponents),
            board,
            n_sims=sims,
        )

    if verbose:
        print(f"Your hand: {cards_str(hero)}")
        if board:
            print(f"Board: {cards_str(board)}")
        print(f"Opponents: {'、'.join(_opp_desc(o) for o in opponents) if opponents else 'none'}")
        print(f"Sims: {sims:,}" + (" (ranges, pure-Python path)" if has_range else " (numpy vectorized)"))
        print("-" * 40)
        print(
            f"Win: {_fmt_pct(result['win'])}    Tie: {_fmt_pct(result['tie'])}    "
            f"Lose: {_fmt_pct(result['lose'])}"
        )
    return result


def run_odds_range(
    hero_range_text: str,
    opp_texts: list[str],
    board_text: str,
    sims: int | None = None,
    verbose: bool = True,
) -> dict[str, float]:
    """Range analysis: hero's whole range vs opponents; aggregate + best/worst combos."""
    hero_range = parse_hand_range(hero_range_text)
    opponents = [parse_opponent(t) for t in opp_texts]
    board = parse_cards_list(board_text) if board_text.strip() else []
    if len(board) not in (0, 3, 4, 5):
        raise CardError(f"board must be 0/3/4/5 cards, got {len(board)}")

    has_range_opp = any(isinstance(o, RangeSpec) for o in opponents)
    if sims is None:
        sims = 20_000 if has_range_opp else 100_000
    n_combos = len(hero_range.combos)
    per = max(1, sims // n_combos)

    agg = {"win": 0.0, "tie": 0.0, "lose": 0.0}
    per_combo: list[tuple[tuple[int, int], dict[str, float]]] = []
    for combo in hero_range.combos:
        if has_range_opp:
            r = monte_carlo(list(combo), opponents, board, n_sims=per)
        else:
            from ..core.equity_np import monte_carlo_np

            r = monte_carlo_np(
                list(combo),
                _exact_opponents(opponents),
                board,
                n_sims=per,
            )
        per_combo.append((combo, r))
        for k in agg:
            agg[k] += r[k] * per
    total = sum(agg.values())
    for k in agg:
        agg[k] /= total

    if verbose:
        print(f"Hero range: {hero_range_text} ({n_combos} combos)")
        if board:
            print(f"Board: {cards_str(board)}")
        print(f"Opponents: {'、'.join(_opp_desc(o) for o in opponents) if opponents else 'none'}")
        print(f"Sims: {per:,} per combo x {n_combos} combos")
        print("-" * 40)
        print(
            f"Range win: {_fmt_pct(agg['win'])}    Tie: {_fmt_pct(agg['tie'])}    "
            f"Lose: {_fmt_pct(agg['lose'])}"
        )
        best = max(per_combo, key=lambda x: x[1]["win"])
        worst = min(per_combo, key=lambda x: x[1]["win"])
        print(f"Best combo: {cards_str(list(best[0]))} {_fmt_pct(best[1]['win'])}")
        print(f"Worst combo: {cards_str(list(worst[0]))} {_fmt_pct(worst[1]['win'])}")
    return agg


def interactive_odds() -> None:
    """Interactive win-rate calculator."""
    print("== Win-rate calculator ==")
    print("Range syntax examples: random | QQ | 22-55 | AKs | AKo | AK | AsKd")
    hero_text = input("Your hand (e.g. Ah Kh): ").strip()
    opp_texts: list[str] = []
    for i in range(1, 9):
        t = input(f"Opponent {i} (hand/range/random, Enter to finish): ").strip()
        if not t:
            break
        opp_texts.append(t)
    board_text = input("Board (e.g. 2s 3c 4d, 0/3/4/5 cards, Enter to skip): ").strip()
    sims_text = input("Sims (Enter for default): ").strip()
    sims = int(sims_text) if sims_text else None

    try:
        run_odds(hero_text, opp_texts, board_text, sims)
    except (CardError, ValueError) as e:
        print(f"Input error: {e}")
    except EOFError:
        print()  # input interrupted, exit quietly
