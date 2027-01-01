<h1 align="center">humanagain</h1>

<p align="center"><b>Rewrite AI-sounding drafts in a human voice<br>using style profiles built from pre-2022 writing</b></p>

<p align="center">
  <img alt="python" src="https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white">
  <a href="https://github.com/jeonjw85/humanagain/actions/workflows/tests.yml"><img alt="tests" src="https://github.com/jeonjw85/humanagain/actions/workflows/tests.yml/badge.svg?branch=main"></a>
  <a href="https://pypi.org/project/humanagain/"><img alt="pypi" src="https://img.shields.io/pypi/v/humanagain"></a>
  <img alt="license" src="https://img.shields.io/badge/license-MIT-green">
</p>

<p align="center"><a href="README.md">한국어</a></p>

`humanagain` is a local CLI pipeline that rewrites AI-generated or AI-edited drafts to match the vocabulary, rhythm, and structure of a chosen profile: a Korean tech blog, a personal essay blog, an English publication, or a classic fiction collection.

It is not a single prompt. A draft goes through splitting, rule-based trimming, exemplar retrieval, LLM rewriting, multi-critic verification, and a targeted revision loop. Every edit is checked and logged, and any candidate that changes facts is rolled back.

## See it

Reproducible with the public demo profile `en-demo` (four public-domain English short stories and essays included in this repository).

**Input**

> In conclusion, reading old books is very meaningful. We often assume that newer information is more valuable, but it is worth noting that old stories contain timeless insights into human nature. For example, a novel published in 1936 still moves readers today. Moreover, classics help us understand the language and culture of their time. In summary, reading old books is not just a hobby, but a way to reflect on ourselves.

**Output** (`en-demo`, `--candidates 2`)

> To conclude, the reading of old books is meaningful. We often assume that newer information is more valuable, yet old stories contain timeless insights into human nature, and a novel published in 1936 still moves readers today. Classics, moreover, help us understand the language and culture of their time. Such reading is more than a hobby: it is a way to reflect on ourselves.

- 2/2 blocks passed, 0 rollbacks, 2 rounds
- trim removed `very`
- `it is worth noting` and `not just ... but` rewritten
- `1936` preserved, 148 exemplars retrieved

## Features

- **Profile packs as data.** `profiles/<name>/` holds the corpus, style statistics, exemplars, rules, and an optional learned critic. Swap profiles with `--profile`.
- **Pre-AI cutoff.** Default `2021-12-31`, configurable per profile.
- **Corpus ingestion.** Import local files, sitemaps, RSS/Atom feeds, or a single URL with `ingest`, with cutoff filtering and generated frontmatter.
- **Protected spans.** Numbers with units (`100ms`), dates, quotes, URLs, proper nouns, and negations are tracked and verified against rewrites.
- **Rule-based trim.** Phrase-level rules remove filler and formulaic phrases, never touch protected spans, and log every deletion with a reason.
- **Exemplar retrieval.** Real paragraphs from the profile corpus are retrieved as style references for each paragraph being rewritten.
- **Hard rewrite constraints.** Facts, numbers, names, quotes, claims, and stance must be preserved. No new concrete details.
- **Document pass.** Duplicate paragraphs are removed, repeated paragraph openers across three or more paragraphs become document feedback for the affected paragraphs.
- **Multi-critic verification.** Rule critic (including Korean ending consistency and English contraction and passive ratios), learned human-ness critic, and deterministic faithfulness checks with an optional LLM judge.
- **Targeted revision loop.** Only failing blocks are rewritten. Findings are fed back to the model. Best-of-N prefers hard-clean candidates, and unfaithful candidates are rolled back.
- **Reports.** Final text, word diff, per-block scores, remaining findings, trim log, document pass log, and specificity warnings.
- **Evaluation harness.** Generates AI-ified eval sets from held-out profile documents, measures faithfulness, rule pass rates, and edit distance, and harvests hard negatives for retraining.
- **OpenCode integration.** Auto-detects the current OpenCode session model, accepts `--model <provider>/<model-id>`, and ships a project command and skill. Secrets are never copied into the repository.

## Quick start

### 1. Install

From the repository (includes demo profiles and development setup):

```bash
git clone https://github.com/jeonjw85/humanagain.git
cd humanagain
uv sync
```

From PyPI (CLI with your own profiles):

```bash
uv tool install humanagain
humanagain --help
```

The PyPI package bundles the built-in language rules and the demo profiles (`ko-demo`, `en-demo`). On first use a demo profile is copied to `~/.cache/humanagain/profiles/` so analysis output stays writable. The console script `humanagain` and `python -m humanagain` are equivalent.

### 2. Connect a model

Option A, environment variables:

```bash
export HUMANAGAIN_LLM_BASE_URL="https://your-endpoint/v1"
export HUMANAGAIN_LLM_API_KEY="..."
export HUMANAGAIN_LLM_MODEL="your-model-id"
```

Option B, explicit OpenCode provider spec:

```bash
--model <provider>/<model-id>
```

`--model` resolves `baseURL`, API key, and model id from OpenCode config files (global and project `opencode.json(c)`, `.opencode/`, `auth.json`, `{env:VAR}` references, and provider `env` lists). Inside an OpenCode session, the current session model is detected automatically when env vars and `--model` are unset.

### 3. Try the included demo

```bash
uv run humanagain analyze --profile en-demo

uv run humanagain rewrite draft.md \
  --profile en-demo \
  --candidates 2 \
  --out out.md \
  --report report.json
```

### 4. Build your own profile

```bash
# Local folder, sitemap, RSS/Atom feed, or single page
uv run humanagain ingest --profile profiles/ko-blog --source ./old-posts --license own
uv run humanagain ingest --profile profiles/ko-blog --source https://blog.example/sitemap.xml --license licensed

uv run humanagain analyze --profile profiles/ko-blog
```

Corpus files are gitignored except for the public demo profiles (`en-demo`, `ko-demo`). Declare a `license` per source in `profile.yaml`: `own`, `public-domain`, `permissive`, or `licensed`.

Without a corpus, rewriting still works using rules and generic defaults, but profile statistics and exemplar retrieval are skipped.

## How it works

```text
draft.md
  |
  +- splitter          blocks (heading / paragraph / list / quote / code / table / frontmatter)
  |                    sentences, protected spans, language
  +- document pass     drop duplicate paragraphs, flag repeated paragraph openers
  +- rule trim         safe filler and formulaic deletions outside protected spans (logged)
  +- retriever         top-k real human paragraphs from the profile exemplar index
  +- rewriter          style spec + exemplars + constraints + critic feedback -> 1..N candidates
  +- critics           rule + learned (soft) + faithfulness
  +- controller        accept best hard-clean candidate, feed findings back, retry up to
  |                    max_rounds, roll back on failure or no improvement
  +- report            final text + diff + scores + findings + trim log + document notes
```

Non-prose blocks (`quote`, `code`, `table`, `frontmatter`) pass through untouched. Paragraphs that already pass the rule critic are skipped. Rewrite candidates are always verified against the original paragraph.

## Profile packs

```text
src/humanagain/profiles/ko-demo/   # built-in demo, copied to ~/.cache/humanagain/profiles/ on first use
  profile.yaml          # metadata, cutoff, aggression, corpus sources, licenses
  rules.yaml            # threshold and pattern overrides on top of the language base
  corpus/               # pre-AI human writing (committed for ko-demo, gitignored otherwise)
  style.json            # generated by analyze
  exemplars.idx         # generated by analyze (JSONL with vectors)
  exemplars.meta.json   # generated by analyze (embedder class and dimension)
  critic/model.json     # generated by learned_train
```

Optional profile key `faithfulness_judge: true` always enables the LLM faithfulness judge for that profile.

| Profile | Language | Register | Corpus |
|---|---|---|---|
| `en-demo` | English | classic fiction | 4 public-domain stories and essays included (pre-1929) |
| `ko-demo` | Korean | classic fiction | 5 public-domain stories included (published 1921-1925) |
| `ko-blog` | Korean | personal essay | skeleton, add your own |
| `en-blog` | English | personal essay | skeleton, add your own |
| `ko-note` | Korean | note (terse style) | skeleton, add your own |
| `ko-book` | Korean | book | skeleton, add your own |
| `ko-business` | Korean | business | skeleton, add your own |
| `en-note` | English | note | skeleton, add your own |
| `ko-techblog` | Korean | explainer | local example, licensed, not in git |

`rules.yaml` layers over the bundled language packs in `src/humanagain/rules/ko/base.yaml` and `src/humanagain/rules/en/base.yaml`.

Corpus documents are split deterministically into `train` (85%) and `eval` (15%) by document id hash. Style statistics and exemplars use train only.

## CLI reference

| Command | Purpose |
|---|---|
| `analyze --profile PATH` | Compute `style.json` and build the exemplar index |
| `rewrite DRAFT --profile PATH` | Rewrite a draft, emit text or a JSON report, or print a report only with `--review` |
| `eval --profile PATH --evalset PATH` | Measure faithfulness, rule pass rates, and similarity |
| `prepare-evalset --profile PATH --out PATH` | Generate an AI-ified eval set from eval-split corpus documents |
| `ingest --profile PATH --source SRC` | Import local files, sitemap, feed, or URL into the corpus |
| `harvest-negatives --profile PATH --evalset PATH --out PATH` | Collect pipeline outputs as hard negatives |

### `rewrite` options

| Option | Default | Description |
|---|---|---|
| `--mode rewrite\|trim-only` | `rewrite` | Full rewrite loop, or deletion-only LLM pass |
| `--aggression low\|medium\|high` | profile value | Rule-trim aggressiveness |
| `--candidates K` | `1` | Candidate rewrites per round (best-of-N) |
| `--max-rounds N` | `2` | Maximum revision rounds per block |
| `--model PROVIDER/MODEL` | unset | Resolve model from OpenCode config |
| `--out PATH` | stdout | Write final text |
| `--report PATH` | unset | Write JSON report |
| `--report-md PATH` | unset | Write markdown report |
| `--review` | off | Print markdown report only, do not write `--out` |

## Critics

| Critic | Kind | What it checks |
|---|---|---|
| `rule` | deterministic | banned phrases, filler and hedge ratio, connector repetition, sentence-length variation, em dash ban, middle dot ban, short-sentence run cap, ellipsis caps, opener diversity, tricolon repetition, bullet symmetry, Korean ending mixing, English contraction and passive ratios |
| `learned` | trained, soft | probability that a paragraph reads human, from stylometric features plus embeddings |
| `faithfulness` | deterministic, optional LLM judge | protected spans and negations preserved, no new numbers, dates, quotes, URLs, or named entities |

- Hard findings (banned phrases, faithfulness violations) must be fixed, or the candidate is rejected or rolled back.
- Soft findings drive feedback and candidate ranking. Among faithful candidates, hard-clean ones always outrank candidates with hard findings.
- Info findings (for example, "no concrete detail") are reported only. The pipeline never invents specifics.
- The learned critic is soft-only, capped at a 0.25 weight, and loaded only when its held-out AUC reached 0.7.

## Evaluation and retraining

```bash
uv run humanagain prepare-evalset --profile ko-demo --count 10 --out evalset.jsonl
uv run humanagain eval --profile ko-demo --evalset evalset.jsonl

uv run humanagain harvest-negatives \
  --profile profiles/ko-techblog --evalset evalset.jsonl --out negatives.jsonl

uv run python -m humanagain.learned_train \
  --profile profiles/ko-techblog \
  --out profiles/ko-techblog/critic/model.json \
  --max-positives 80 --hard-negatives negatives.jsonl
```

`eval` reports `faithfulness_pass_rate`, `rule_pass_rate_before`, `rule_pass_rate_after`, and `similarity_mean`. Blind human rating is still manual.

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
- **The document pass is heuristic.** It removes exact duplicates and flags repeated openers; it does not rewrite whole document structure.
- **Korean proper noun detection is limited.** Deterministic checks only detect ASCII capitalized entities. Enable the LLM judge per profile or via environment variable for stricter checks.
- **The learned critic needs data.** Tiny corpora fail the AUC gate by design.
- **Corpus licensing is your responsibility.** Licensed corpora stay local and are never committed.

## Testing

```bash
uv run pytest -q
```

CI runs the same command on push and pull request via GitHub Actions.

## License

MIT. See [LICENSE](LICENSE).
