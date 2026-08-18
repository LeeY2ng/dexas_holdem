"""`python -m poker` entry point: subcommand dispatch."""

from __future__ import annotations

import argparse
import sys

from . import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="poker", description="Texas Hold'em CLI practice tool"
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    play_p = sub.add_parser("play", help="play a session against the AI")
    play_p.add_argument("--config", help="path to a config file")
    play_p.add_argument("--players", type=int, help="total players incl. you (2~9)")
    play_p.add_argument("--sb", type=int, help="small blind")
    play_p.add_argument("--bb", type=int, help="big blind")
    play_p.add_argument("--stack", type=int, help="starting stack")
    play_p.add_argument(
        "--difficulty", choices=["easy", "medium", "hard"], default=None,
        help="AI difficulty",
    )
    play_p.add_argument("--seed", type=int, help="random seed (reproducible session)")
    play_p.add_argument("--record", metavar="FILE", help="record the session to a JSON file")

    odds = sub.add_parser("odds", help="win-rate calculator")
    odds.add_argument("--hero", help="your hand, e.g. 'Ah Kh'")
    odds.add_argument("--hero-range", help="your range, e.g. 'QQ+, AKs' (range analysis)")
    odds.add_argument("--opp", action="append",
                      help="opponent: hand/range/random (repeatable)")
    odds.add_argument("--board", default="", help="board, e.g. '2s 3c 4d' (0/3/4/5 cards)")
    odds.add_argument("--sims", type=int, default=None, help="number of simulations")

    replay_p = sub.add_parser("replay", help="replay a recorded session")
    replay_p.add_argument("file", help="session record file (.json)")
    replay_p.add_argument("--all", action="store_true",
                          help="show everything at once, no per-hand pause")

    cfg_p = sub.add_parser("config", help="view / initialize configuration")
    cfg_p.add_argument("--config", help="path to a config file")
    cfg_p.add_argument("--init", nargs="?", const="config.json", metavar="PATH",
                       help="write a sample config file")

    serve_p = sub.add_parser("serve", help="host a remote-play server (authoritative)")
    serve_p.add_argument("--port", type=int, default=8080)
    serve_p.add_argument("--bind", default="0.0.0.0")
    serve_p.add_argument("--token", default=None, help="join token (recommended)")
    serve_p.add_argument("--players", type=int, default=2, help="total players 2~9")
    serve_p.add_argument("--ai", type=int, default=0, help="AI seats among players")
    serve_p.add_argument("--sb", type=int, default=1)
    serve_p.add_argument("--bb", type=int, default=2)
    serve_p.add_argument("--stack", type=int, default=200)
    serve_p.add_argument("--difficulty", default="medium",
                         choices=["easy", "medium", "hard"])
    serve_p.add_argument("--seed", type=int, default=None)

    conn_p = sub.add_parser("connect", help="play remotely against a server")
    conn_p.add_argument("host", help="server address (host or host:port)")
    conn_p.add_argument("--port", type=int, default=8080)
    conn_p.add_argument("--name", default="Player")
    conn_p.add_argument("--token", default=None)

    args = parser.parse_args(argv)

    if args.command == "play":
        from .commands.play import play_session
        from .config import load_config

        cfg, _ = load_config(
            args.config,
            overrides={
                "num_players": args.players,
                "small_blind": args.sb,
                "big_blind": args.bb,
                "starting_stack": args.stack,
                "ai_difficulty": args.difficulty,
                "rng_seed": args.seed,
            },
        )
        play_session(cfg, record_path=args.record)
    elif args.command == "odds":
        from .commands.odds import interactive_odds, run_odds, run_odds_range

        if args.hero and args.hero_range:
            print("--hero and --hero-range cannot be used together")
            return 2
        if args.hero_range:
            run_odds_range(args.hero_range, args.opp or [], args.board, args.sims)
        elif args.hero:
            run_odds(args.hero, args.opp or [], args.board, args.sims)
        else:
            interactive_odds()
    elif args.command == "replay":
        from .commands.replay_cmd import run_replay

        run_replay(args.file, all_at_once=args.all)
    elif args.command == "config":
        from .commands.config_cmd import init_config, show_config

        if args.init is not None:
            init_config(args.init)
        else:
            show_config(args.config)
    elif args.command == "serve":
        from .commands.serve import serve

        serve(port=args.port, bind=args.bind, token=args.token,
              num_players=args.players, ai_count=args.ai,
              small_blind=args.sb, big_blind=args.bb, starting_stack=args.stack,
              difficulty=args.difficulty, seed=args.seed)
    elif args.command == "connect":
        from .commands.connect import connect

        host = args.host
        port = args.port
        if ":" in host and not host.startswith("["):
            host, _, port_s = host.rpartition(":")
            port = int(port_s)
        return connect(host, port, args.name, args.token)
    return 0


if __name__ == "__main__":
    sys.exit(main())
