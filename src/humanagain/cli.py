import argparse
import json
import sys
from pathlib import Path

from humanagain.analyze import analyze_profile
from humanagain.controller import RewriteConfig
from humanagain.corpus import CorpusError
from humanagain.critic.rule import RuleCritic
from humanagain.embeddings import EmbeddingError, embedder_from_env
from humanagain.evaluator import (
    evaluate_samples,
    load_eval_set,
    prepare_eval_set,
    write_eval_set,
)
from humanagain.hard_negatives import collect_hard_negatives, write_hard_negatives
from humanagain.ingest import ingest_source
from humanagain.opencode_config import OpenCodeConfigError
from humanagain.pipeline import build_pipeline_from_env, resolve_provider_and_model
from humanagain.profile import LICENSES, ProfileError, load_profile, resolve_profile
from humanagain.providers import ProviderError
from humanagain.report import render_report_markdown, report_to_dict


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="humanagain", description="Rewrite drafts in a human profile voice")
    sub = parser.add_subparsers(dest="command")

    rewrite = sub.add_parser("rewrite", help="Rewrite a draft using a profile")
    rewrite.add_argument("draft")
    rewrite.add_argument("--profile", required=True)
    rewrite.add_argument("--mode", choices=("rewrite", "trim-only"), default="rewrite")
    rewrite.add_argument("--aggression", choices=("low", "medium", "high"), default=None)
    rewrite.add_argument("--candidates", type=int, default=1)
    rewrite.add_argument("--max-rounds", type=int, default=2)
    rewrite.add_argument("--model", default=None, help="OpenCode provider/model spec, e.g. <provider>/<model-id>")
    rewrite.add_argument("--out")
    rewrite.add_argument("--report")
    rewrite.add_argument("--report-md", default=None, help="Write a markdown report to this path")
    rewrite.add_argument("--review", action="store_true", help="Print the markdown report and do not write --out")

    analyze = sub.add_parser("analyze", help="Analyze a profile corpus")
    analyze.add_argument("--profile", required=True)

    eval_cmd = sub.add_parser("eval", help="Run the evaluation harness")
    eval_cmd.add_argument("--profile", required=True)
    eval_cmd.add_argument("--evalset", required=True)
    eval_cmd.add_argument("--candidates", type=int, default=1)
    eval_cmd.add_argument("--max-rounds", type=int, default=2)
    eval_cmd.add_argument("--model", default=None, help="OpenCode provider/model spec")

    prep = sub.add_parser("prepare-evalset", help="Generate an eval set from profile eval-split documents")
    prep.add_argument("--profile", required=True)
    prep.add_argument("--out", required=True)
    prep.add_argument("--count", type=int, default=10)
    prep.add_argument("--model", default=None, help="OpenCode provider/model spec")

    ingest = sub.add_parser("ingest", help="Import local files, a sitemap, a feed or a URL into a profile corpus")
    ingest.add_argument("--profile", required=True)
    ingest.add_argument("--source", required=True, help="Local file/directory, sitemap URL, feed URL or page URL")
    ingest.add_argument("--license", choices=LICENSES, default=None)
    ingest.add_argument("--max-items", type=int, default=None)
    ingest.add_argument("--overwrite", action="store_true")

    harvest = sub.add_parser("harvest-negatives", help="Collect pipeline outputs from an eval set as hard negatives")
    harvest.add_argument("--profile", required=True)
    harvest.add_argument("--evalset", required=True)
    harvest.add_argument("--out", required=True)
    harvest.add_argument("--model", default=None)
    harvest.add_argument("--min-chars", type=int, default=40)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)

    if args.command in ("rewrite", "eval"):
        if getattr(args, "candidates", 1) < 1:
            print("error: --candidates must be >= 1", file=sys.stderr)
            return 2
        if getattr(args, "max_rounds", 0) < 0:
            print("error: --max-rounds must be >= 0", file=sys.stderr)
            return 2

    if args.command == "rewrite":
        try:
            profile = load_profile(resolve_profile(args.profile))
            config = RewriteConfig(
                mode=args.mode,
                aggression=args.aggression,
                candidates=args.candidates,
                max_rounds=args.max_rounds,
            )
            pipeline = build_pipeline_from_env(profile, config, model=args.model)
            text = Path(args.draft).read_text(encoding="utf-8")
            report = pipeline.rewrite_text(text)
        except (ProfileError, CorpusError, ProviderError, EmbeddingError, OpenCodeConfigError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        if args.review:
            print(render_report_markdown(report))
        else:
            if args.out:
                Path(args.out).write_text(report.final + "\n", encoding="utf-8")
            else:
                print(report.final)
        if args.report:
            Path(args.report).write_text(
                json.dumps(report_to_dict(report), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        if args.report_md:
            Path(args.report_md).write_text(render_report_markdown(report), encoding="utf-8")
        return 0

    if args.command == "analyze":
        try:
            profile = analyze_profile(resolve_profile(args.profile), embedder_from_env())
        except (ProfileError, CorpusError, EmbeddingError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"wrote {profile.root / 'style.json'}")
        return 0

    if args.command == "eval":
        try:
            profile = load_profile(resolve_profile(args.profile))
            samples = load_eval_set(Path(args.evalset))
            config = RewriteConfig(candidates=args.candidates, max_rounds=args.max_rounds)
            pipeline = build_pipeline_from_env(profile, config, model=args.model)
            metrics = evaluate_samples(samples, pipeline, RuleCritic(profile))
        except (ProfileError, CorpusError, ProviderError, EmbeddingError, OpenCodeConfigError, OSError, KeyError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(metrics.to_dict(), ensure_ascii=False, indent=2))
        return 0

    if args.command == "prepare-evalset":
        try:
            profile = load_profile(resolve_profile(args.profile))
            provider, model_name = resolve_provider_and_model(args.model)
            samples = prepare_eval_set(profile, provider, model_name, count=args.count)
            write_eval_set(Path(args.out), samples)
        except (ProfileError, CorpusError, ProviderError, EmbeddingError, OpenCodeConfigError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"wrote {args.out} ({len(samples)} samples)")
        return 0

    if args.command == "ingest":
        try:
            profile = load_profile(resolve_profile(args.profile))
            license_name = args.license or profile.sources[0].license
            result = ingest_source(
                profile,
                args.source,
                license=license_name,
                max_items=args.max_items,
                overwrite=args.overwrite,
            )
        except (ProfileError, CorpusError, OSError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(
            f"written {result.written}, skipped_existing {result.skipped_existing}, "
            f"skipped_cutoff {result.skipped_cutoff}, skipped_empty {result.skipped_empty}, "
            f"errors {result.errors}"
        )
        return 0

    if args.command == "harvest-negatives":
        try:
            profile = load_profile(resolve_profile(args.profile))
            samples = load_eval_set(Path(args.evalset))
            pipeline = build_pipeline_from_env(profile, RewriteConfig(), model=args.model)
            texts = collect_hard_negatives(samples, pipeline, min_chars=args.min_chars)
            write_hard_negatives(Path(args.out), texts)
        except (ProfileError, CorpusError, ProviderError, EmbeddingError, OpenCodeConfigError, OSError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"wrote {args.out} ({len(texts)} hard negatives)")
        return 0

    parser.print_help()
    return 0
