"""Config system tests: defaults, file loading, precedence, validation, sample."""

import pytest

from poker.config import (
    ConfigError,
    default_config,
    find_config_file,
    load_config,
    write_sample_config,
)

SAMPLE = """\
{
  "game": {
    "num_players": 4,
    "human_name": "Mike",
    "ai_names": ["Ann", "Ben", "Cat"],
    "small_blind": 5,
    "big_blind": 10,
    "starting_stack": 500
  },
  "ai": {
    "difficulty": "hard",
    "equity_sims": 500
  },
  "display": {
    "hud_sims": 20000
  },
  "random": {
    "seed": 42
  }
}
"""


def test_defaults_sane():
    cfg = default_config()
    assert cfg.num_players == 3
    assert cfg.small_blind == 1 and cfg.big_blind == 2
    assert cfg.starting_stack == 200
    assert cfg.ai_difficulty == "medium"
    cfg.validate()


def test_load_from_file(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(SAMPLE, encoding="utf-8")
    cfg, path = load_config(explicit=str(p))
    assert path == p
    assert cfg.num_players == 4
    assert cfg.human_name == "Mike"
    assert cfg.small_blind == 5 and cfg.big_blind == 10
    assert cfg.starting_stack == 500
    assert cfg.ai_difficulty == "hard"
    assert cfg.equity_sims == 500
    assert cfg.hud_sims == 20_000
    assert cfg.rng_seed == 42


def test_cli_overrides_file(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(SAMPLE, encoding="utf-8")
    cfg, _ = load_config(
        explicit=str(p),
        overrides={"num_players": 6, "small_blind": 1, "ai_difficulty": "easy"},
    )
    assert cfg.num_players == 6        # CLI overrides the file
    assert cfg.small_blind == 1
    assert cfg.starting_stack == 500   # untouched values keep the file's
    assert cfg.ai_difficulty == "easy"


def test_invalid_values_raise(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text('{"game": {"num_players": 1}}', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(explicit=str(p))

    p.write_text('{"game": {"big_blind": 0}}', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(explicit=str(p))

    p.write_text('{"ai": {"difficulty": "pro"}}', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(explicit=str(p))


def test_bad_json_raises(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("not [valid json", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(explicit=str(p))

    p.write_text("[1, 2, 3]", encoding="utf-8")  # not a JSON object
    with pytest.raises(ConfigError):
        load_config(explicit=str(p))


def test_ai_names_padded_for_more_players(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(
        '{"game": {"num_players": 6, "ai_names": ["Ann", "Ben"]}}',
        encoding="utf-8",
    )
    cfg, _ = load_config(explicit=str(p))
    assert len(cfg.ai_names) == 5  # padded up to num_players - 1
    assert cfg.ai_names[2] == "AI1"


def test_sample_config_roundtrip(tmp_path):
    p = tmp_path / "config.json"
    write_sample_config(p)
    cfg, path = load_config(explicit=str(p))
    assert path == p
    assert cfg.num_players == 3
    assert cfg.ai_difficulty == "medium"
    assert cfg.hud_sims == 10_000
    assert cfg.rng_seed is None  # JSON null seed


def test_find_config_precedence(tmp_path, monkeypatch):
    monkeypatch.delenv("POKER_CONFIG", raising=False)
    # Explicit path wins
    a = tmp_path / "a.json"
    a.write_text('{"game": {"num_players": 2}}', encoding="utf-8")
    b = tmp_path / "b.json"
    b.write_text('{"game": {"num_players": 5}}', encoding="utf-8")
    cfg, path = load_config(explicit=str(a))
    assert cfg.num_players == 2 and path == a

    # Environment variable
    monkeypatch.setenv("POKER_CONFIG", str(b))
    cfg, path = load_config()
    assert cfg.num_players == 5 and path == b

    # Project-local config.json (working directory)
    monkeypatch.delenv("POKER_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    local = tmp_path / "config.json"
    local.write_text('{"game": {"num_players": 8}}', encoding="utf-8")
    cfg, path = load_config()
    assert cfg.num_players == 8 and path == local

    # None of the above -> defaults
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config.json").unlink()
    assert find_config_file() is None
    cfg, path = load_config()
    assert path is None and cfg.num_players == 3
