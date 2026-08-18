"""`poker config`: view / initialize configuration."""

from __future__ import annotations

from ..config import (
    DEFAULT_CONFIG_NAME,
    ConfigError,
    config_to_dict,
    load_config,
    write_sample_config,
)


def show_config(explicit: str | None = None) -> None:
    cfg, path = load_config(explicit)
    print(f"Config source: {path if path else 'built-in defaults'}")
    print("-" * 40)
    d = config_to_dict(cfg)
    for section, items in d.items():
        print(f"[{section}]")
        for k, v in items.items():
            print(f"  {k} = {v!r}")
    print("-" * 40)
    print("Override priority: CLI arguments > config file > built-in defaults")


def init_config(path: str = DEFAULT_CONFIG_NAME) -> None:
    from pathlib import Path

    p = Path(path)
    if p.exists():
        print(f"{p} already exists, not overwritten. Delete it or use --init with a new path.")
        return
    write_sample_config(p)
    print(f"Sample config written to: {p}")
    print(f"Run `poker play --config {p}` to use it, or edit it and run `poker play` (auto-read)")
