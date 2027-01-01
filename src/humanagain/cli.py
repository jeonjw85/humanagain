import argparse
import sys
from pathlib import Path

from humanagain.analyze import analyze_profile
from humanagain.corpus import CorpusError
from humanagain.embeddings import embedder_from_env
from humanagain.profile import ProfileError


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
        try:
            profile = analyze_profile(Path(args.profile), embedder_from_env())
        except (ProfileError, CorpusError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"wrote {profile.root / 'style.json'}")
        return 0
    parser.print_help()
    return 0
