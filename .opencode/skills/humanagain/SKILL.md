---
name: humanagain
description: Rewrite or review Korean or English drafts with the local humanagain CLI using a style profile (for example profiles/ko-techblog, ko-blog, ko-note). Use when the user asks to make a draft sound human, remove AI-sounding tone, apply a writing profile, or review a draft for AI tics.
---

# humanagain

Local CLI pipeline in this repository. Run commands from the repository root.

## Review (no file writes)

```bash
uv run python -m humanagain rewrite <draft.md> --profile profiles/ko-techblog --review
```

Prints a markdown report: per-block scores, remaining findings, trim log, diff.

## Apply

```bash
uv run python -m humanagain rewrite <draft.md> \
  --profile profiles/ko-techblog \
  --out <out.md> --report <report.json>
```

Options: `--candidates K` (best-of-N), `--max-rounds N`, `--mode trim-only` (deletions only),
`--aggression low|medium|high`, `--model <provider>/<model-id>`.

## Model selection

- Explicit `--model <provider>/<model-id>` wins.
- Otherwise `HUMANAGAIN_LLM_BASE_URL`, `HUMANAGAIN_LLM_API_KEY`, `HUMANAGAIN_LLM_MODEL` env vars are used.
- Otherwise the CLI auto-detects the current OpenCode session model from `OPENCODE_SESSION_ID`.

## Other commands

- `uv run python -m humanagain ingest --profile <dir> --source <path|url> [--license own]`
- `uv run python -m humanagain analyze --profile <dir>`
- `uv run python -m humanagain prepare-evalset --profile <dir> --out evalset.jsonl --count 10`
- `uv run python -m humanagain eval --profile <dir> --evalset evalset.jsonl`
- `uv run python -m humanagain.learned_train --profile <dir> --out <dir>/critic/model.json --max-positives 80`

## Notes

- Profiles: `profiles/ko-techblog` (explainer, licensed corpus local only), `ko-blog`, `en-blog`, `ko-note`.
- Corpus files live in `profiles/<name>/corpus/` and are gitignored.
- Never invent facts: the pipeline rolls back candidates that change numbers, dates, quotes, names, or negations.
