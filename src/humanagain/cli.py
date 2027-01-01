import argparse
import sys


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="humanagain", description="Rewrite drafts in a human profile voice")
    sub = parser.add_subparsers(dest="command")

    rewrite = sub.add_parser("rewrite", help="Rewrite a draft using a profile")
    rewrite.add_argument("draft", nargs="?")
    rewrite.add_argument("--profile", required=True)

    analyze = sub.add_parser("analyze", help="Analyze a profile corpus")
    analyze.add_argument("--profile", required=True)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)

    if args.command == "rewrite":
        print("not implemented", file=sys.stderr)
        return 2
    if args.command == "analyze":
        print("not implemented", file=sys.stderr)
        return 2
    parser.print_help()
    return 0
