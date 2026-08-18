"""Configuration (v0.4): built-in defaults < config.json < CLI arguments.

Config file lookup order (first existing wins):
1. --config explicit path
2. POKER_CONFIG environment variable
3. ./config.json (project directory)
4. ~/.config/poker/config.json

Parsed with the Python standard library json; no extra dependencies.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

DIFFICULTIES = ("easy", "medium", "hard")
DEFAULT_CONFIG_NAME = "config.json"
ENV_VAR = "POKER_CONFIG"


class ConfigError(ValueError):
    """Invalid configuration."""


@dataclass
class Config:
    # Game
    num_players: int = 3            # total players including the human, 2~9
    human_name: str = "You"
    ai_names: list[str] = field(default_factory=lambda: ["Alice", "Bob"])
    small_blind: int = 1
    big_blind: int = 2
    starting_stack: int = 200       # = 100 big blinds
    # AI
    ai_difficulty: str = "medium"
    equity_sims: int = 300          # Monte Carlo sims per AI postflop decision
    # Display
    hud_sims: int = 10_000          # Monte Carlo sims for the in-game HUD win rate
    # Randomness
    rng_seed: int | None = None     # set to reproduce a session; None = random

    def validate(self) -> None:
        if not (2 <= self.num_players <= 9):
            raise ConfigError(f"num_players must be 2~9, got {self.num_players}")
        if self.small_blind <= 0 or self.big_blind <= 0:
            raise ConfigError(
                f"blinds must be positive (SB {self.small_blind}, BB {self.big_blind})"
            )
        if self.starting_stack <= 0:
            raise ConfigError(f"starting_stack must be positive, got {self.starting_stack}")
        if self.ai_difficulty not in DIFFICULTIES:
            raise ConfigError(
                f"ai_difficulty must be one of {DIFFICULTIES}, got {self.ai_difficulty!r}"
            )
        if self.equity_sims < 1 or self.hud_sims < 1:
            raise ConfigError("sim counts must be positive")
        if self.rng_seed is not None and self.rng_seed < 0:
            raise ConfigError("rng_seed cannot be negative")
        # Pad AI names to fill all seats
        need = max(0, self.num_players - 1 - len(self.ai_names))
        self.ai_names = self.ai_names + [f"AI{i}" for i in range(1, need + 1)]


def default_config() -> Config:
    return Config()


def find_config_file(explicit: str | None = None) -> Path | None:
    """Finds the config file by priority; None if none exists."""
    candidates: list[Path | None] = []
    if explicit:
        candidates.append(Path(explicit))
    env = os.environ.get(ENV_VAR)
    if env:
        candidates.append(Path(env))
    candidates.append(Path(DEFAULT_CONFIG_NAME).resolve())
    candidates.append(Path.home() / ".config" / "poker" / DEFAULT_CONFIG_NAME)
    for c in candidates:
        if c is not None and c.is_file():
            return c
    return None


def load_config(
    explicit: str | None = None, overrides: dict | None = None
) -> tuple[Config, Path | None]:
    """Loads config: defaults < file < overrides. Returns (config, file used)."""
    cfg = default_config()
    path = find_config_file(explicit)
    if path is not None:
        cfg = _apply_json(cfg, path)
    if overrides:
        cfg = apply_overrides(cfg, overrides)
    cfg.validate()
    return cfg, path


def _apply_json(cfg: Config, path: Path) -> Config:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise ConfigError(f"cannot read config {path}: {e}")
    if not isinstance(data, dict):
        raise ConfigError(f"config {path} must be a JSON object")
    game = data.get("game", {}) or {}
    ai = data.get("ai", {}) or {}
    display = data.get("display", {}) or {}
    rand = data.get("random", {}) or {}

    mapping = {
        "num_players": game.get("num_players"),
        "human_name": game.get("human_name"),
        "ai_names": game.get("ai_names"),
        "small_blind": game.get("small_blind"),
        "big_blind": game.get("big_blind"),
        "starting_stack": game.get("starting_stack"),
        "ai_difficulty": ai.get("difficulty"),
        "equity_sims": ai.get("equity_sims"),
        "hud_sims": display.get("hud_sims"),
        "rng_seed": rand.get("seed"),
    }
    for key, value in mapping.items():
        if value is not None:
            setattr(cfg, key, value)
    return cfg


def apply_overrides(cfg: Config, overrides: dict) -> Config:
    """Applies CLI overrides (None values are skipped)."""
    for key, value in overrides.items():
        if value is not None:
            if not hasattr(cfg, key):
                raise ConfigError(f"unknown config key: {key}")
            setattr(cfg, key, value)
    return cfg


SAMPLE_CONFIG = {
    "game": {
        "num_players": 3,          # total players including the human, 2~9
        "human_name": "You",
        "ai_names": ["Alice", "Bob"],
        "small_blind": 1,
        "big_blind": 2,
        "starting_stack": 200,     # = 100 big blinds
    },
    "ai": {
        "difficulty": "medium",    # easy / medium / hard
        "equity_sims": 300,        # Monte Carlo sims per AI postflop decision
    },
    "display": {
        "hud_sims": 10000,         # Monte Carlo sims for the in-game HUD win rate
    },
    "random": {
        "seed": None,              # set a number to reproduce a session; null = random
    },
}


def write_sample_config(path: str | Path = DEFAULT_CONFIG_NAME) -> Path:
    p = Path(path)
    p.write_text(
        json.dumps(SAMPLE_CONFIG, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return p


def config_to_dict(cfg: Config) -> dict:
    """Converts the config to a display/write-friendly dict."""
    d = asdict(cfg)
    return {
        "game": {k: d[k] for k in
                 ("num_players", "human_name", "ai_names", "small_blind",
                  "big_blind", "starting_stack")},
        "ai": {"difficulty": d["ai_difficulty"], "equity_sims": d["equity_sims"]},
        "display": {"hud_sims": d["hud_sims"]},
        "random": {"seed": d["rng_seed"]},
    }
