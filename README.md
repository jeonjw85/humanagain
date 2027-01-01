# humanagain

**Rewrite AI-sounding drafts in a human voice — using style profiles built from pre-2022 writing.**

`humanagain` is a local CLI pipeline that takes an AI-generated (or AI-edited) draft and rewrites it to match the vocabulary, rhythm, and structure of a chosen *profile*: a Korean tech blog, a personal essay blog, an English publication, and so on.

It is deliberately not a single prompt. A draft travels through splitting, rule-based trimming, exemplar retrieval, LLM rewriting, multi-critic verification, and a targeted revision loop. Every edit is checked and logged, and anything that changes facts is rolled back.

---

## Table of contents

- [Why](#why)
- [Features](#features)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Install](#install)
- [Quick start](#quick-start)
- [CLI reference](#cli-reference)
- [Profile packs](#profile-packs)
- [Critics](#critics)
- [Evaluation](#evaluation)
- [Environment variables](#environment-variables)
- [Example run](#example-run)
- [Testing](#testing)
- [Limitations and roadmap](#limitations-and-roadmap)

---

## Why

AI-sounding text has two layers:

1. **Surface tics** — stock phrases, uniform sentence lengths, symmetrical bullets, overused connectors, formulaic intros/outros. These can be measured and checked.
2. **Voice** — rhythm, word choice, punctuation habits, how paragraphs open and end. This comes from real writing, not instructions.

`humanagain` attacks both: a profile pack supplies statistical targets and real example paragraphs from pre-AI human writing, while deterministic and optional learned critics verify the output. The original draft remains the source of truth for *what* is said. The profile only influences *how* it is said.

---

## Features

- **Profile packs as data** — `profiles/<name>/` holds corpus, style stats, exemplars, rules, and an optional learned critic. Swap profiles with `--profile`.
- **Pre-AI cutoff** — default `2021-12-31`, configurable per profile.
- **Protected spans** — numbers, dates, quotes, URLs, proper nouns, and negations are tracked and checked against rewrites.
- **Rule-based trim** — removes filler and formulaic phrases by phrase-level rules, never touching protected spans, and logs every deletion with a reason.
- **Exemplar retrieval (RAG)** — finds real paragraphs from the profile corpus similar to the paragraph being rewritten and passes them as style references.
- **LLM rewriting with hard constraints** — facts, numbers, names, quotes, claims, and stance must be preserved; no new concrete details.
- **Multi-critic verification**
  - rule critic (banned phrases, rhythm, punctuation, list symmetry, ending consistency, specificity)
  - learned human-ness critic (logistic regression on stylometry + embeddings, AUC-gated)
  - faithfulness checks (deterministic; optional LLM judge)
- **Targeted revision loop** — rewrites only failing paragraphs, feeds failed findings back to the model, supports best-of-N with hard-clean preference, and rolls back unfaithful candidates.
- **Reports** — final text, word-level diff, per-paragraph scores, remaining findings, trim log, specificity warnings.
- **Evaluation harness** — creates AI-ified eval sets from held-out profile documents and measures faithfulness, rule pass rates, and edit distance.
- **OpenCode model resolution** — `--model <provider>/<model-id>` reuses providers already configured in OpenCode config files, without copying secrets into this repo.

---

## How it works

```text
draft.md
  │
  ├─ splitter          blocks (heading / paragraph / list / quote / code / table / frontmatter)
  │                    sentences, protected spans, language
  │
  ├─ rule trim         safe filler/formulaic deletions outside protected spans (logged)
  │
  ├─ retriever         top-k real human paragraphs from the profile's exemplar index
  │
  ├─ rewriter          profile style spec + exemplars + constraints + critic feedback
  │                    → 1..N candidate rewrites
  │
  ├─ critics           rule + learned (soft) + faithfulness
  │
  ├─ controller        accept best hard-clean candidate, feed findings back, retry
  │                    up to max_rounds; roll back on failure or no improvement
  │
  └─ report            final text + diff + scores + findings + trim log
```

Non-prose blocks (`quote`, `code`, `table`, `frontmatter`) are passed through untouched. Paragraphs that already pass the rule critic are skipped to avoid needless edits.

---

## Requirements

- Python 3.12+
- [`uv`](https://docs.astral.sh/uv/)
- An OpenAI-compatible chat completions endpoint (environment variables or an OpenCode provider config)

`scikit-learn` is only needed for training the learned critic; inference uses plain Python.

---

## Install

```bash
uv sync
uv run pytest -q
```

---

## Quick start

### 1. Pick a model

**Option A — environment variables**

```bash
export HUMANAGAIN_LLM_BASE_URL="https://your-endpoint/v1"
export HUMANAGAIN_LLM_API_KEY="..."
export HUMANAGAIN_LLM_MODEL="your-model-id"
```

**Option B — reuse an OpenCode provider**

```bash
uv run python -m humanagain rewrite draft.md \
  --profile profiles/ko-techblog \
  --model <provider>/<model-id>
```

`--model` resolves `baseURL`, API key, and the model id from OpenCode config (global/project `opencode.json(c)`, `.opencode/`, `auth.json`, `{env:VAR}` references, and provider `env` lists). Keys are read at runtime and never printed or written to the repository.

### 2. Add a corpus

Put `.md` or `.txt` files in `profiles/<name>/corpus/`. A file is one document; an optional frontmatter sets the year used for cutoff filtering:

```markdown
---
title: "Some old post"
year: 2019
---

Body text...
```

Corpus files are gitignored. Use `license: own | public-domain | permissive | licensed` in `profile.yaml` as appropriate.

### 3. Analyze the profile

```bash
uv run python -m humanagain analyze --profile profiles/ko-techblog
```

Writes `style.json`, `exemplars.idx`, and `exemplars.meta.json` into the profile directory.

### 4. Rewrite a draft

```bash
uv run python -m humanagain rewrite draft.md \
  --profile profiles/ko-techblog \
  --model <provider>/<model-id> \
  --candidates 2 \
  --out out.md \
  --report report.json
```

### 5. Evaluate

```bash
# Generate AI-ified drafts from the profile's eval-split documents
uv run python -m humanagain prepare-evalset \
  --profile profiles/ko-techblog --count 10 \
  --model <provider>/<model-id> --out evalset.jsonl

# Run the evaluation harness
uv run python -m humanagain eval \
  --profile profiles/ko-techblog --evalset evalset.jsonl \
  --model <provider>/<model-id>
```

### 6. Train the learned critic (optional)

```bash
uv run python -m humanagain.learned_train \
  --profile profiles/ko-techblog \
  --out profiles/ko-techblog/critic/model.json \
  --model <provider>/<model-id> \
  --max-positives 80
```

Trains on human paragraphs from the profile plus AI-generated negatives. The model is saved only if held-out AUC ≥ 0.7; otherwise it is written with `active: false` and ignored by the pipeline.

---

## CLI reference

| Command | Purpose |
|---|---|
| `analyze --profile PATH` | Compute `style.json` and build the exemplar index from the corpus |
| `rewrite DRAFT --profile PATH` | Rewrite a draft and emit text and/or a JSON report |
| `eval --profile PATH --evalset PATH` | Measure faithfulness, rule pass rates, and similarity |
| `prepare-evalset --profile PATH --out PATH` | Generate an AI-ified eval set from eval-split corpus documents |

### `rewrite` options

| Option | Default | Description |
|---|---|---|
| `--mode rewrite\|trim-only` | `rewrite` | Full rewrite loop, or deletion-only LLM pass |
| `--aggression low\|medium\|high` | profile value | Rule-trim aggressiveness |
| `--candidates K` | `1` | Candidate rewrites per round (best-of-N) |
| `--max-rounds N` | `2` | Maximum revision rounds per paragraph |
| `--model PROVIDER/MODEL` | — | Resolve model from OpenCode config |
| `--out PATH` | stdout | Write final text to a file |
| `--report PATH` | — | Write the JSON report |

---

## Profile packs

```text
profiles/ko-techblog/
  profile.yaml          # metadata, cutoff, aggression, corpus sources, licenses
  rules.yaml            # threshold and pattern overrides on top of the language base
  corpus/               # pre-AI human writing (gitignored)
  style.json            # generated by analyze
  exemplars.idx         # generated by analyze (JSONL with vectors)
  exemplars.meta.json   # generated by analyze (embedder class + dimension)
  critic/model.json     # generated by learned_train
```

### `profile.yaml`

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

- `license` is required per source. `licensed` material stays local and gitignored.
- `cutoff` filters documents whose `year` is newer than the cutoff year.
- Every corpus document is deterministically assigned to `train` (85%) or `eval` (15%) by document id hash. Style stats and exemplars use train only.

### `rules.yaml`

Profile rules are layered over `rules/ko/base.yaml` or `rules/en/base.yaml`:

- `banned`: pattern rules with severity (`hard`/`soft`), hint, and `max_count`
- `fillers`, `hedges`, `connectors`, `endings`: pattern lists used for ratio/consistency metrics
- `thresholds`: field-level overrides (unset values fall back to `style.json` percentiles and built-in defaults)
- `trim`: phrase-level deletion rules with an aggression level and reason

### Shipped profiles

| Profile | Language | Register | Corpus |
|---|---|---|---|
| `ko-blog` | Korean | personal essay | skeleton — add your own |
| `en-blog` | English | personal essay | skeleton — add your own |
| `ko-techblog` | Korean | explainer | corpus collected locally, licensed, not in git |

---

## Critics

| Critic | Kind | What it checks |
|---|---|---|
| `rule` | deterministic | banned phrases, filler/hedge ratio, connector repetition, sentence-length variation, em dash ban / ellipsis caps, opener diversity, tricolon repetition, bullet symmetry, Korean ending mixing |
| `learned` | trained, soft | probability that a paragraph reads human, from stylometric features + embeddings |
| `faithfulness` | deterministic + optional LLM judge | protected spans preserved, negations preserved, no new numbers/dates/quotes/URLs/entities |

- **Hard** findings (banned phrases, faithfulness violations) must be fixed or the candidate is rejected/rolled back.
- **Soft** findings drive iterative feedback and candidate ranking. Among faithful candidates, hard-clean ones always outrank candidates with hard findings.
- **Info** findings (e.g., "no concrete detail") are reported only; the pipeline never invents specifics.
- The learned critic is soft-only, capped at a 0.25 weight, and only active when its training AUC passed the gate.

---

## Evaluation

`prepare-evalset` takes held-out (eval-split) human paragraphs and asks an LLM to rewrite them in generic AI style. `eval` then runs the pipeline on those drafts and reports:

- `faithfulness_pass_rate` — share of samples with preserved facts and no rollback
- `rule_pass_rate_before` / `rule_pass_rate_after` — block-level rule pass rate before and after rewriting
- `similarity_mean` — token similarity between AI draft and final output (over-editing signal)

Blind human rating is still a manual step; the harness only automates the measurable signals.

---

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

---

## Example run

Before (AI draft excerpt):

> 결론적으로, 캐시는 매우 강력한 도구이지만 잘못 사용하면 오히려 독이 될 수 있습니다. ... 예를 들어 Redis를 도입하면 응답 시간이 30%에서 100ms 수준으로 줄어들 수 있습니다. 또한, 캐시는 ... 요약하면, 캐시를 도입하기 전에 먼저 병목이 어디인지 측정하고, TTL과 무효화 정책을 설계하는 것이 중요합니다.

After (`profiles/ko-techblog`, `--candidates 2`):

> 캐시는 강력한 도구이지만 잘못 사용하면 오히려 독이 될 수 있습니다. ... 예를 들어 Redis를 도입하면 응답 시간이 30%에서 100ms 수준으로 줄어들 수 있습니다. 또한 캐시는 ... 캐시를 도입하기 전에 먼저 병목이 어디인지 측정하고, TTL과 무효화 정책을 설계해야 합니다.

- 3/3 blocks passed, 0 rollbacks
- trim removed `매우` and `결론적으로,`
- `Redis`, `30%`, `100ms`, the quoted sentence, and `TTL` were preserved

---

## Testing

```bash
uv run pytest -q
```

The suite covers splitting, profile loading, corpus analysis, trimming, embeddings, retrieval, provider retries/fallback, rewriting, all critics, controller behavior, reporting, CLI flows, evaluation, and learned-critic training/gating.

---

## Limitations and roadmap

- Paragraph-level rewriting only; there is no separate document-level rewrite pass yet.
- English register metrics (contraction/passive rates) are not implemented; Korean ending consistency is.
- List symmetry is heuristic; `ko-techblog` overrides the threshold to `0.08` based on the measured corpus distribution.
- The learned critic needs a reasonably sized corpus; tiny corpora fail the AUC gate by design.
- Blind human evaluation remains manual.
- Corpus collection and licensing are user responsibilities; licensed corpora are never committed.
