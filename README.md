# humanagain

**Rewrite AI-sounding drafts in a human voice, using style profiles built from pre-2022 writing.**

`humanagain` is a local CLI pipeline that takes an AI-generated or AI-edited draft and rewrites it to match the vocabulary, rhythm, and structure of a chosen profile: a Korean tech blog, a personal essay blog, an English publication, and so on.

It is not a single prompt. A draft goes through splitting, rule-based trimming, exemplar retrieval, LLM rewriting, multi-critic verification, and a targeted revision loop. Every edit is checked and logged, and anything that changes facts is rolled back.

## See it

Input:

> 결론적으로, 캐시는 매우 강력한 도구이지만 잘못 사용하면 오히려 독이 될 수 있습니다. 우리는 흔히 "캐시를 붙이면 빨라진다"고 생각하지만, 이는 단순한 기술적 선택이 아니라 시스템 전체의 일관성과 복잡성을 함께 고려해야 하는 문제입니다. 예를 들어 Redis를 도입하면 응답 시간이 30%에서 100ms 수준으로 줄어들 수 있습니다. 또한, 캐시는 데이터가 변했을 때 언제 무효화할 것인지에 대한 명확한 전략이 필요합니다. 요약하면, 캐시를 도입하기 전에 먼저 병목이 어디인지 측정하고, TTL과 무효화 정책을 설계하는 것이 중요합니다.

Output (`profiles/ko-techblog`, `--candidates 2`):

> 캐시는 강력한 도구이지만 잘못 사용하면 오히려 독이 될 수 있습니다. 우리는 흔히 "캐시를 붙이면 빨라진다"고 생각하지만, 이는 단순한 기술적 선택이 아니라 시스템 전체의 일관성과 복잡성을 함께 고려해야 하는 문제입니다. 예를 들어 Redis를 도입하면 응답 시간이 30%에서 100ms 수준으로 줄어들 수 있습니다. 또한, 캐시는 데이터가 변했을 때 언제 무효화할 것인지에 대한 명확한 전략이 필요합니다. 캐시를 도입하기 전에 먼저 병목이 어디인지 측정하고, TTL과 무효화 정책을 설계해야 합니다.

- 3/3 blocks passed, 0 rollbacks
- trim removed `매우` and `결론적으로,`
- `요약하면` removed, `~하는 것이 중요합니다` rewritten
- `Redis`, `30%`, `100ms`, the quoted sentence, and `TTL` preserved

## Features

- **Profile packs as data.** `profiles/<name>/` holds the corpus, style statistics, exemplars, rules, and an optional learned critic. Swap profiles with `--profile`.
- **Pre-AI cutoff.** Default `2021-12-31`, configurable per profile.
- **Protected spans.** Numbers, dates, quotes, URLs, proper nouns, and negations are tracked and verified against rewrites.
- **Rule-based trim.** Phrase-level rules remove filler and formulaic phrases, never touch protected spans, and log every deletion with a reason.
- **Exemplar retrieval.** Real paragraphs from the profile corpus are retrieved as style references for each paragraph being rewritten.
- **Hard rewrite constraints.** Facts, numbers, names, quotes, claims, and stance must be preserved. No new concrete details.
- **Multi-critic verification.** Rule critic, learned human-ness critic, and deterministic faithfulness checks with an optional LLM judge.
- **Targeted revision loop.** Only failing blocks are rewritten. Failed findings are fed back to the model. Best-of-N prefers hard-clean candidates, and unfaithful candidates are rolled back.
- **Reports.** Final text, word diff, per-block scores, remaining findings, trim log, and specificity warnings.
- **Evaluation harness.** Generates AI-ified eval sets from held-out profile documents and measures faithfulness, rule pass rates, and edit distance.
- **OpenCode model resolution.** `--model <provider>/<model-id>` reuses providers already configured in OpenCode, without copying secrets into this repo.

## Quick start

### 1. Install

```bash
uv sync
```

### 2. Point it at a model

Option A, environment variables:

```bash
export HUMANAGAIN_LLM_BASE_URL="https://your-endpoint/v1"
export HUMANAGAIN_LLM_API_KEY="..."
export HUMANAGAIN_LLM_MODEL="your-model-id"
```

Option B, reuse an OpenCode provider:

```bash
--model <provider>/<model-id>
```

`--model` resolves `baseURL`, API key, and model id from OpenCode config files (global and project `opencode.json(c)`, `.opencode/`, `auth.json`, `{env:VAR}` references, and provider `env` lists). Keys are read at runtime and never printed or written to the repository.

### 3. Add a corpus (recommended)

Put `.md` or `.txt` files in `profiles/<name>/corpus/`. One file is one document. Optional frontmatter sets the year used by the cutoff filter:

```markdown
---
title: "Some old post"
year: 2019
---

Body text...
```

Corpus files are gitignored. Declare a `license` per source in `profile.yaml`: `own`, `public-domain`, `permissive`, or `licensed`.

Without a corpus, rewriting still works using rules and generic defaults, but profile statistics and exemplar retrieval are skipped.

### 4. Run

```bash
# Compute style.json and build the exemplar index
uv run python -m humanagain analyze --profile profiles/ko-techblog

# Rewrite a draft
uv run python -m humanagain rewrite draft.md \
  --profile profiles/ko-techblog \
  --model <provider>/<model-id> \
  --candidates 2 \
  --out out.md \
  --report report.json
```

## How it works

```text
draft.md
  |
  +- splitter          blocks (heading / paragraph / list / quote / code / table / frontmatter)
  |                    sentences, protected spans, language
  +- rule trim         safe filler and formulaic deletions outside protected spans (logged)
  +- retriever         top-k real human paragraphs from the profile exemplar index
  +- rewriter          style spec + exemplars + constraints + critic feedback -> 1..N candidates
  +- critics           rule + learned (soft) + faithfulness
  +- controller        accept best hard-clean candidate, feed findings back, retry up to
  |                    max_rounds, roll back on failure or no improvement
  +- report            final text + diff + scores + findings + trim log
```

Non-prose blocks (`quote`, `code`, `table`, `frontmatter`) pass through untouched. Paragraphs that already pass the rule critic are skipped. Rewrites are verified against the original paragraph, never against a previous rewrite.

## Profile packs

```text
profiles/ko-techblog/
  profile.yaml          # metadata, cutoff, aggression, corpus sources, licenses
  rules.yaml            # threshold and pattern overrides on top of the language base
  corpus/               # pre-AI human writing (gitignored)
  style.json            # generated by analyze
  exemplars.idx         # generated by analyze (JSONL with vectors)
  exemplars.meta.json   # generated by analyze (embedder class and dimension)
  critic/model.json     # generated by learned_train
```

```yaml
name: ko-techblog
language: ko
register: explainer
cutoff: 2021-12-31
aggression: medium
sources:
  - path: "corpus/**/*"
    license: licensed
    years: [2016, 2021]
```

`rules.yaml` layers over `rules/ko/base.yaml` or `rules/en/base.yaml`:

- `banned`: pattern rules with severity (`hard` or `soft`), hint, and `max_count`
- `fillers`, `hedges`, `connectors`, `endings`: pattern lists for ratio and consistency metrics
- `thresholds`: field-level overrides; unset values fall back to `style.json` percentiles and built-in defaults
- `trim`: phrase-level deletion rules with an aggression level and reason

Corpus documents are split deterministically into `train` (85%) and `eval` (15%) by document id hash. Style statistics and exemplars use train only.

| Profile | Language | Register | Corpus |
|---|---|---|---|
| `ko-blog` | Korean | personal essay | skeleton, add your own |
| `en-blog` | English | personal essay | skeleton, add your own |
| `ko-techblog` | Korean | explainer | local, licensed, not in git |

## CLI reference

| Command | Purpose |
|---|---|
| `analyze --profile PATH` | Compute `style.json` and build the exemplar index |
| `rewrite DRAFT --profile PATH` | Rewrite a draft and emit text and/or a JSON report |
| `eval --profile PATH --evalset PATH` | Measure faithfulness, rule pass rates, and similarity |
| `prepare-evalset --profile PATH --out PATH` | Generate an AI-ified eval set from eval-split corpus documents |

### `rewrite` options

| Option | Default | Description |
|---|---|---|
| `--mode rewrite\|trim-only` | `rewrite` | Full rewrite loop, or deletion-only LLM pass |
| `--aggression low\|medium\|high` | profile value | Rule-trim aggressiveness |
| `--candidates K` | `1` | Candidate rewrites per round (best-of-N) |
| `--max-rounds N` | `2` | Maximum revision rounds per block |
| `--model PROVIDER/MODEL` | unset | Resolve model from OpenCode config |
| `--out PATH` | stdout | Write final text to a file |
| `--report PATH` | unset | Write the JSON report |

## Critics

| Critic | Kind | What it checks |
|---|---|---|
| `rule` | deterministic | banned phrases, filler and hedge ratio, connector repetition, sentence-length variation, em dash ban, ellipsis caps, opener diversity, tricolon repetition, bullet symmetry, Korean ending mixing |
| `learned` | trained, soft | probability that a paragraph reads human, from stylometric features plus embeddings |
| `faithfulness` | deterministic, optional LLM judge | protected spans and negations preserved, no new numbers, dates, quotes, URLs, or named entities |

- Hard findings (banned phrases, faithfulness violations) must be fixed, or the candidate is rejected or rolled back.
- Soft findings drive feedback and candidate ranking. Among faithful candidates, hard-clean ones always outrank candidates with hard findings.
- Info findings (for example, "no concrete detail") are reported only. The pipeline never invents specifics.
- The learned critic is soft-only, capped at a 0.25 weight, and loaded only when its held-out AUC reached 0.7.

## Evaluation

```bash
uv run python -m humanagain prepare-evalset \
  --profile profiles/ko-techblog --count 10 \
  --model <provider>/<model-id> --out evalset.jsonl

uv run python -m humanagain eval \
  --profile profiles/ko-techblog --evalset evalset.jsonl \
  --model <provider>/<model-id>
```

`prepare-evalset` takes held-out human paragraphs and asks an LLM to rewrite them in generic AI style. `eval` reports:

- `faithfulness_pass_rate`: share of samples with preserved facts and no rollback
- `rule_pass_rate_before` and `rule_pass_rate_after`: block-level rule pass rate
- `similarity_mean`: token similarity between draft and final (over-editing signal)

Blind human rating is still manual.

### Train the learned critic

```bash
uv run python -m humanagain.learned_train \
  --profile profiles/ko-techblog \
  --out profiles/ko-techblog/critic/model.json \
  --model <provider>/<model-id> \
  --max-positives 80
```

Trains on human paragraphs from the profile plus AI-generated negatives. The model is saved with `active: false` when held-out AUC is below 0.7 and is then ignored by the pipeline.

## Environment variables

| Variable | Purpose |
|---|---|
| `HUMANAGAIN_LLM_BASE_URL` | OpenAI-compatible base URL |
| `HUMANAGAIN_LLM_API_KEY` | API key |
| `HUMANAGAIN_LLM_MODEL` | Model id sent in requests |
| `HUMANAGAIN_LLM_FALLBACK_BASE_URL` | Optional fallback endpoint |
| `HUMANAGAIN_LLM_FALLBACK_API_KEY` | Optional fallback API key |
| `HUMANAGAIN_LLM_FALLBACK_MODEL` | Model id used by the fallback provider |
| `HUMANAGAIN_EMBED_BASE_URL` | Optional OpenAI-compatible embeddings endpoint |
| `HUMANAGAIN_EMBED_API_KEY` | Embeddings API key |
| `HUMANAGAIN_EMBED_MODEL` | Embeddings model id |
| `HUMANAGAIN_FAITHFULNESS_JUDGE` | Set to `1` to enable the optional LLM faithfulness judge |

Without embedding variables, a deterministic local hashing embedder is used.

## When not to use it

- **Do not use it to game AI detectors.** The goal is prose that reads naturally to people, not passing a classifier.
- **It will not add substance.** If a draft has no real specifics, the output will sound more human but still feel hollow. The pipeline flags this instead of inventing details.
- **It is paragraph-level.** There is no separate document-level rewrite pass yet.
- **Metrics are Korean-first.** English register indicators such as contraction and passive rates are not implemented.
- **List symmetry is heuristic.** `ko-techblog` overrides the threshold to `0.08` from its corpus distribution.
- **The learned critic needs data.** Tiny corpora fail the AUC gate by design.
- **Corpus licensing is your responsibility.** Licensed corpora stay local and are never committed.

## Testing

```bash
uv run pytest -q
```

The suite covers splitting, profile loading, corpus analysis, trimming, embeddings, retrieval, provider retries and fallback, rewriting, all critics, controller behavior, reporting, CLI flows, evaluation, and learned-critic training and gating.
