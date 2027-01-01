# humanagain

**AI 같은 초안을 사람 목소리로 다시 씁니다. 2022년 이전 글에서 만든 스타일 프로파일을 사용합니다.**

`humanagain`은 AI가 쓰거나 다듬은 초안을 선택한 프로파일(한국어 기술 블로그, 개인 에세이 블로그, 영문 매체 등)의 어휘·리듬·구조에 맞게 다시 쓰는 로컬 CLI 파이프라인입니다.

단일 프롬프트가 아닙니다. 초안이 분할, 규칙 기반 trim, 예시 검색, LLM 재작성, 다중 채점기 검증, 표적 수정 루프를 거칩니다. 모든 수정은 검증·기록되며, 사실을 바꾸는 후보는 롤백됩니다.

## 실제 결과

입력:

> 결론적으로, 캐시는 매우 강력한 도구이지만 잘못 사용하면 오히려 독이 될 수 있습니다. 우리는 흔히 "캐시를 붙이면 빨라진다"고 생각하지만, 이는 단순한 기술적 선택이 아니라 시스템 전체의 일관성과 복잡성을 함께 고려해야 하는 문제입니다. 예를 들어 Redis를 도입하면 응답 시간이 30%에서 100ms 수준으로 줄어들 수 있습니다. 또한, 캐시는 데이터가 변했을 때 언제 무효화할 것인지에 대한 명확한 전략이 필요합니다. 요약하면, 캐시를 도입하기 전에 먼저 병목이 어디인지 측정하고, TTL과 무효화 정책을 설계하는 것이 중요합니다.

출력 (`profiles/ko-techblog`, `--candidates 2`):

> 캐시는 강력한 도구이지만 잘못 사용하면 오히려 독이 될 수 있습니다. 우리는 흔히 "캐시를 붙이면 빨라진다"고 생각하지만, 이는 단순한 기술적 선택이 아니라 시스템 전체의 일관성과 복잡성을 함께 고려해야 하는 문제입니다. 예를 들어 Redis를 도입하면 응답 시간이 30%에서 100ms 수준으로 줄어들 수 있습니다. 또한, 캐시는 데이터가 변했을 때 언제 무효화할 것인지에 대한 명확한 전략이 필요합니다. 캐시를 도입하기 전에 먼저 병목이 어디인지 측정하고, TTL과 무효화 정책을 설계해야 합니다.

- 블록 3/3 통과, 롤백 0
- trim이 `매우`, `결론적으로,` 제거
- `요약하면` 삭제, `~하는 것이 중요합니다` 재작성
- `Redis`, `30%`, `100ms`, 인용문, `TTL` 보존

## 기능

- **데이터로서의 프로파일 팩.** `profiles/<name>/`에 코퍼스, 문체 통계, 예시, 규칙, 선택적 학습 채점기가 들어 있습니다. `--profile`로 갈아끼웁니다.
- **AI 이전 기준일.** 기본값 `2021-12-31`, 프로파일별 설정 가능.
- **보호 구간.** 숫자, 날짜, 인용, URL, 고유명사, 부정 표현을 추적하고 재작성 결과와 대조합니다.
- **규칙 기반 trim.** 구 단위 규칙으로 군더더기와 상투 표현을 제거합니다. 보호 구간은 건드리지 않고, 삭제마다 사유를 기록합니다.
- **예시 검색.** 프로파일 코퍼스에서 현재 문단과 비슷한 실제 문단을 찾아 문체 참고로 넣습니다.
- **강한 재작성 제약.** 사실, 수치, 이름, 인용, 주장, 화자 태도를 보존해야 하며 새 구체적 사실을 추가할 수 없습니다.
- **다중 채점기 검증.** 규칙 채점기, 학습 human-ness 채점기, 결정적 의미 보존 검사와 선택적 LLM 심판.
- **표적 수정 루프.** 실패한 블록만 다시 씁니다. 실패 항목은 모델에 피드백으로 전달됩니다. best-of-N은 hard finding이 없는 후보를 우선하고, 의미가 바뀐 후보는 롤백합니다.
- **리포트.** 최종 글, 단어 diff, 블록별 점수, 남은 이슈, trim 로그, 구체성 경고.
- **평가 하네스.** 보류된 프로파일 문서로 AI 말투 평가셋을 만들어 의미 보존율, 규칙 통과율, 수정 거리를 측정합니다.
- **OpenCode 모델 해석.** `--model <provider>/<model-id>`는 OpenCode에 이미 설정된 provider를 재사용합니다. 비밀 키를 이 저장소로 복사하지 않습니다.

## 빠른 시작

### 1. 설치

```bash
uv sync
```

### 2. 모델 연결

방법 A, 환경 변수:

```bash
export HUMANAGAIN_LLM_BASE_URL="https://your-endpoint/v1"
export HUMANAGAIN_LLM_API_KEY="..."
export HUMANAGAIN_LLM_MODEL="your-model-id"
```

방법 B, OpenCode provider 재사용:

```bash
--model <provider>/<model-id>
```

`--model`은 OpenCode 설정 파일(전역·프로젝트 `opencode.json(c)`, `.opencode/`, `auth.json`, `{env:VAR}` 참조, provider `env` 목록)에서 `baseURL`, API 키, 모델 id를 해석합니다. 키는 실행 시에만 읽고 출력하거나 저장소에 쓰지 않습니다.

### 3. 코퍼스 추가 (권장)

`profiles/<name>/corpus/`에 `.md` 또는 `.txt` 파일을 넣습니다. 파일 하나가 문서 하나입니다. 앞부분 frontmatter로 기준일 필터에 쓸 연도를 지정할 수 있습니다:

```markdown
---
title: "Some old post"
year: 2019
---

Body text...
```

코퍼스 파일은 gitignore 대상입니다. `profile.yaml`의 각 source에 `license`를 선언하세요: `own`, `public-domain`, `permissive`, `licensed`.

코퍼스가 없어도 규칙과 기본값만으로 재작성은 동작하지만, 프로파일 통계와 예시 검색은 건너뜁니다.

### 4. 실행

```bash
# style.json 생성 및 예시 인덱스 구축
uv run python -m humanagain analyze --profile profiles/ko-techblog

# 초안 재작성
uv run python -m humanagain rewrite draft.md \
  --profile profiles/ko-techblog \
  --model <provider>/<model-id> \
  --candidates 2 \
  --out out.md \
  --report report.json
```

## 동작 방식

```text
draft.md
  |
  +- splitter          블록(제목 / 문단 / 목록 / 인용 / 코드 / 표 / frontmatter)
  |                    문장, 보호 구간, 언어
  +- rule trim         보호 구간 밖의 안전한 군더더기·상투 표현 삭제 (기록됨)
  +- retriever         프로파일 예시 인덱스에서 가까운 실제 사람 문단 top-k
  +- rewriter          스타일 스펙 + 예시 + 제약 + 채점기 피드백 -> 후보 1..N개
  +- critics           규칙 + 학습(soft) + 의미 보존
  +- controller        hard finding 없는 최선 후보 채택, 피드백 반영, max_rounds까지
  |                    재시도, 실패·개선 없음 시 롤백
  +- report            최종 글 + diff + 점수 + 남은 이슈 + trim 로그
```

비산문 블록(`quote`, `code`, `table`, `frontmatter`)은 손대지 않고 통과시킵니다. 이미 규칙 채점기를 통과한 문단은 건너뜁니다. 재작성 후보는 이전 재작성본이 아니라 항상 원본 문단과 대조해 검증합니다.

## 프로파일 팩

```text
profiles/ko-techblog/
  profile.yaml          # 메타데이터, 기준일, 공격성, 코퍼스 출처, 라이선스
  rules.yaml            # 언어 기본 규칙 위에 덧씌우는 임계값·패턴 오버라이드
  corpus/               # AI 이전 사람 글 (gitignored)
  style.json            # analyze가 생성
  exemplars.idx         # analyze가 생성 (벡터 포함 JSONL)
  exemplars.meta.json   # analyze가 생성 (임베더 클래스와 차원)
  critic/model.json     # learned_train이 생성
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

`rules.yaml`은 `rules/ko/base.yaml` 또는 `rules/en/base.yaml` 위에 층을 쌓습니다:

- `banned`: severity(`hard` 또는 `soft`), hint, `max_count`가 있는 패턴 규칙
- `fillers`, `hedges`, `connectors`, `endings`: 비율·일관성 지표에 쓰는 패턴 목록
- `thresholds`: 필드 단위 오버라이드. 비워 두면 `style.json` 백분위수와 기본값 사용
- `trim`: 공격성 단계와 사유가 있는 구 단위 삭제 규칙

코퍼스 문서는 문서 id 해시로 `train`(85%)과 `eval`(15%)에 결정적으로 나뉩니다. 문체 통계와 예시는 train만 사용합니다.

| 프로파일 | 언어 | 레지스터 | 코퍼스 |
|---|---|---|---|
| `ko-blog` | 한국어 | 개인 에세이 | 스켈레톤, 직접 추가 |
| `en-blog` | 영어 | 개인 에세이 | 스켈레톤, 직접 추가 |
| `ko-techblog` | 한국어 | 설명글 | 로컬 수집, licensed, git 미포함 |

## CLI 레퍼런스

| 명령 | 용도 |
|---|---|
| `analyze --profile PATH` | `style.json` 계산 및 예시 인덱스 구축 |
| `rewrite DRAFT --profile PATH` | 초안을 재작성하고 글과/또는 JSON 리포트 출력 |
| `eval --profile PATH --evalset PATH` | 의미 보존율, 규칙 통과율, 유사도 측정 |
| `prepare-evalset --profile PATH --out PATH` | eval 스플릿 문서로 AI 말투 평가셋 생성 |

### `rewrite` 옵션

| 옵션 | 기본값 | 설명 |
|---|---|---|
| `--mode rewrite\|trim-only` | `rewrite` | 전체 재작성 루프 또는 삭제 전용 LLM 패스 |
| `--aggression low\|medium\|high` | 프로파일 값 | 규칙 trim 강도 |
| `--candidates K` | `1` | 라운드당 후보 수 (best-of-N) |
| `--max-rounds N` | `2` | 블록당 최대 수정 라운드 |
| `--model PROVIDER/MODEL` | 없음 | OpenCode 설정에서 모델 해석 |
| `--out PATH` | stdout | 최종 글을 파일로 저장 |
| `--report PATH` | 없음 | JSON 리포트 저장 |

## 채점기

| 채점기 | 종류 | 검사 항목 |
|---|---|---|
| `rule` | 결정적 | 금지 구문, 군더더기·hedging 비율, 접속사 반복, 문장 길이 변화, em dash 금지, 말줄임표 상한, 문장 시작 다양성, 3연 병렬 반복, 불릿 대칭, 한국어 종결체 혼용 |
| `learned` | 학습, soft | 문체 피처와 임베딩으로 계산한 "사람이 쓴 문단일 확률" |
| `faithfulness` | 결정적, 선택적 LLM 심판 | 보호 구간·부정 표현 보존, 새 숫자·날짜·인용·URL·고유명사 추가 금지 |

- hard finding(금지 구문, 의미 보존 위반)은 반드시 고쳐야 하며, 고치지 못한 후보는 거부·롤백됩니다.
- soft finding은 피드백과 후보 순위에 쓰입니다. 의미를 보존한 후보 중에서는 hard finding이 없는 후보가 항상 우선합니다.
- info finding(예: "구체적 내용 없음")은 리포트에만 표시합니다. 파이프라인은 구체성을 지어내지 않습니다.
- 학습 채점기는 soft 신호 전용이며 가중치 상한은 0.25입니다. 보류 평가 AUC가 0.7을 넘은 모델만 불러옵니다.

## 평가

```bash
uv run python -m humanagain prepare-evalset \
  --profile profiles/ko-techblog --count 10 \
  --model <provider>/<model-id> --out evalset.jsonl

uv run python -m humanagain eval \
  --profile profiles/ko-techblog --evalset evalset.jsonl \
  --model <provider>/<model-id>
```

`prepare-evalset`은 보류된 사람 문단을 LLM으로 흔한 AI 말투로 바꿔 평가셋을 만듭니다. `eval`은 다음을 출력합니다:

- `faithfulness_pass_rate`: 의미가 보존되고 롤백이 없었던 샘플 비율
- `rule_pass_rate_before`, `rule_pass_rate_after`: 블록 단위 규칙 통과율
- `similarity_mean`: 초안과 최종 글의 토큰 유사도 (과수정 신호)

블라인드 사람 평가는 여전히 수동입니다.

### 학습 채점기 학습

```bash
uv run python -m humanagain.learned_train \
  --profile profiles/ko-techblog \
  --out profiles/ko-techblog/critic/model.json \
  --model <provider>/<model-id> \
  --max-positives 80
```

프로파일의 사람 문단과 AI 생성 음성 예시로 학습합니다. 보류 평가 AUC가 0.7 미만이면 `active: false`로 저장되고 파이프라인에서 무시됩니다.

## 환경 변수

| 변수 | 용도 |
|---|---|
| `HUMANAGAIN_LLM_BASE_URL` | OpenAI 호환 base URL |
| `HUMANAGAIN_LLM_API_KEY` | API 키 |
| `HUMANAGAIN_LLM_MODEL` | 요청에 보낼 모델 id |
| `HUMANAGAIN_LLM_FALLBACK_BASE_URL` | 선택적 fallback 엔드포인트 |
| `HUMANAGAIN_LLM_FALLBACK_API_KEY` | 선택적 fallback API 키 |
| `HUMANAGAIN_LLM_FALLBACK_MODEL` | fallback provider가 쓸 모델 id |
| `HUMANAGAIN_EMBED_BASE_URL` | 선택적 OpenAI 호환 임베딩 엔드포인트 |
| `HUMANAGAIN_EMBED_API_KEY` | 임베딩 API 키 |
| `HUMANAGAIN_EMBED_MODEL` | 임베딩 모델 id |
| `HUMANAGAIN_FAITHFULNESS_JUDGE` | `1`이면 선택적 LLM 의미 보존 심판 활성화 |

임베딩 변수가 없으면 결정적 로컬 해시 임베더를 씁니다.

## 이런 용도에는 쓰지 마세요

- **AI 탐지기 우회용으로 쓰지 마세요.** 목표는 사람이 자연스럽게 읽히는 글이지 분류기를 통과하는 게 아닙니다.
- **내용을 채워주지는 않습니다.** 초안에 구체적 소재가 없으면 결과는 말투만 사람 같고 속은 비어 보입니다. 파이프라인은 이를 표시만 하고 지어내지 않습니다.
- **문단 단위입니다.** 문서 전체를 아우르는 재작성 패스는 아직 없습니다.
- **지표는 한국어 우선입니다.** 영어 축약형·수동태 비율 같은 레지스터 지표는 아직 없습니다.
- **불릿 대칭은 휴리스틱입니다.** `ko-techblog`는 코퍼스 분포를 근거로 임계값을 `0.08`로 낮춰 두었습니다.
- **학습 채점기는 데이터가 필요합니다.** 작은 코퍼스는 설계상 AUC 게이트를 통과하지 못합니다.
- **코퍼스 라이선스는 사용자 책임입니다.** licensed 코퍼스는 로컬에만 두고 커밋하지 않습니다.

## 테스트

```bash
uv run pytest -q
```

분할, 프로파일 로딩, 코퍼스 분석, trim, 임베딩, 검색, provider 재시도와 fallback, 재작성, 모든 채점기, 컨트롤러 동작, 리포트, CLI 흐름, 평가, 학습 채점기 학습·게이트를 테스트합니다.
