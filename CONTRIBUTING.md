# Contributing

Thanks for taking a look at humanagain.

## Development setup

```bash
uv sync
uv run pytest -q
```

Requirements: Python 3.12+, uv.

## What helps most

- New profile packs with a redistributable corpus (public domain, CC0, CC BY, or your own writing)
- Rule and metric improvements with real examples
- Evaluation sets and blind human ratings
- Bug reports with a small reproducible draft and report

## Ground rules

- Keep facts sacred: rewrite candidates must not add numbers, dates, names, quotes, URLs, or new concrete claims
- Do not add corpus files without a license field and a redistributable license
- Add tests for behavior changes (`uv run pytest -q`)
- Keep commits focused and leave unrelated code alone

## Adding a profile

1. Create `profiles/<name>/profile.yaml` and `rules.yaml`
2. Add `.md` or `.txt` files under `profiles/<name>/corpus/` only if their license allows redistribution
3. Run `uv run humanagain analyze --profile profiles/<name>`
4. Add a test in `tests/test_profiles_shipped.py` if the profile is shipped

## Security and secrets

Never commit API keys, tokens, or private corpus files. Use environment variables or OpenCode config resolution.
