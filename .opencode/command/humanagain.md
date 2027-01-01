---
description: "Rewrite or review a draft with humanagain using the current OpenCode session model"
agent: build
---
Use the `humanagain` CLI on `$ARGUMENTS`.

1. First token of `$ARGUMENTS` is the draft path. If missing, ask the user for the draft path.
2. Profile defaults to `profiles/ko-techblog`. If `$ARGUMENTS` contains `--profile <path>`, use it.
3. Review first (no file writes):
   `uv run python -m humanagain rewrite <draft> --profile <profile> --review`
4. Apply only after the user agrees:
   `uv run python -m humanagain rewrite <draft> --profile <profile> --out <out.md> --report <report.json>`
5. The CLI auto-detects the current OpenCode session model when `HUMANAGAIN_LLM_*` env vars are unset. Pass `--model <provider>/<model-id>` only to override.
6. Summarize in Korean: what changed, remaining findings, trim log.
