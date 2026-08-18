"""Session recording and replay (v1.0).

- Recording: with `poker play --record session.json`, the engine events of each
  hand (deal/street/action/result) plus metadata are stored in a structured record.
- Replay: `poker replay session.json` replays hand by hand (Rich rendering;
  plain text fallback without Rich).

Cards are stored in files as strings (e.g. "As") for readability and
cross-version stability.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .core.cards import card_str

SESSION_VERSION = 1


def _cards_str_list(cards) -> list[str]:
    return [card_str(c) for c in cards]


def _serialize_events(events: list[dict]) -> list[dict]:
    out = []
    for ev in events:
        e = dict(ev)
        if e["type"] == "deal":
            e["holes"] = {str(i): _cards_str_list(h) for i, h in e["holes"].items()}
        elif e["type"] == "street":
            e["board"] = _cards_str_list(e["board"])
        elif e["type"] == "result" and e["showdown"]:
            e["board"] = _cards_str_list(e["board"])
            for h in e["hands"]:
                h["hole"] = _cards_str_list(h["hole"])
        out.append(e)
    return out


def make_hand_record(
    hand_no: int, button: int, small_blind: int, big_blind: int,
    players: list, events: list[dict],
) -> dict:
    """players: list of objects with name/is_human/stack_before."""
    return {
        "hand_no": hand_no,
        "button": button,
        "small_blind": small_blind,
        "big_blind": big_blind,
        "players": [
            {"name": p.name, "is_human": p.is_human, "stack_before": p.stack_before}
            for p in players
        ],
        "events": _serialize_events(events),
    }


def save_session(records: list[dict], path: str | Path, meta: dict | None = None) -> None:
    data = {
        "version": SESSION_VERSION,
        "created": datetime.now(timezone.utc).isoformat(),
        "meta": meta or {},
        "hands": records,
    }
    Path(path).write_text(
        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8"
    )


def load_session(path: str | Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("version") != SESSION_VERSION:
        raise ValueError(f"unsupported session version: {data.get('version')}")
    return data


# ---------- replay rendering ----------

def _player_name(rec: dict, idx: int) -> str:
    p = rec["players"][idx]
    return p["name"] + (" (you)" if p["is_human"] else "")


def _action_text(rec: dict, ev: dict) -> str:
    name = _player_name(rec, ev["idx"])
    kind = ev["action"][0]
    if kind == "fold":
        return f"{name} folds"
    if kind == "check":
        return f"{name} checks"
    if kind == "call":
        return f"{name} calls (total {ev['street_bet']})"
    if kind == "raise_to":
        return f"{name} raises to {ev['action'][1]}" + (" (all-in)" if ev["all_in"] else "")
    if kind == "all_in":
        return f"{name} goes all-in {ev['street_bet']}"
    return f"{name} acts"


def format_hand_record(rec: dict) -> str:
    """Formats one hand record as a plain-text replay."""
    lines = []
    lines.append(f"Hand {rec['hand_no']} | Blinds {rec['small_blind']}/{rec['big_blind']} | "
                 f"Button {_player_name(rec, rec['button'])}")
    for ev in rec["events"]:
        t = ev["type"]
        if t == "deal":
            holes = "  ".join(
                f"{_player_name(rec, int(i))}: {', '.join(cs)}"
                for i, cs in ev["holes"].items()
            )
            lines.append(f"Deal: {holes}")
        elif t == "street":
            from .core.engine import STREET_NAMES

            board = " ".join(ev["board"]) if ev["board"] else "-"
            lines.append(f"-- {STREET_NAMES[ev['street']]} -- Board: {board}")
        elif t == "action":
            lines.append("  " + _action_text(rec, ev))
        elif t == "result":
            if ev["showdown"]:
                lines.append("Showdown:")
                for h in ev["hands"]:
                    if h["folded"]:
                        continue
                    from .core.evaluator import hand_name

                    label = hand_name(tuple(h["best_eval"])) if h["best_eval"] else "?"
                    won = ev["winners"].get(str(h["idx"]), 0)
                    lines.append(
                        f"  {_player_name(rec, h['idx'])}: {' '.join(h['hole'])}  "
                        f"{label}  won ${won}"
                    )
            else:
                for idx, won in ev["winners"].items():
                    lines.append(f"{_player_name(rec, int(idx))} wins ${won} (others folded)")
    return "\n".join(lines)


def replay_text(data: dict) -> str:
    """Plain-text replay of the whole session."""
    parts = [f"Session created at {data.get('created', '?')}"]
    for rec in data["hands"]:
        parts.append("=" * 50)
        parts.append(format_hand_record(rec))
    return "\n".join(parts)
