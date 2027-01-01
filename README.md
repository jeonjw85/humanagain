<h1 align="center">humanagain</h1>

<p align="center"><b>AI 같은 초안을 사람 목소리로 재작성<br>2022년 이전 글에서 만든 스타일 프로파일 사용</b></p>

<p align="center">
  <img alt="python" src="https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white">
  <a href="https://github.com/jeonjw85/humanagain/actions/workflows/tests.yml"><img alt="tests" src="https://github.com/jeonjw85/humanagain/actions/workflows/tests.yml/badge.svg?branch=main"></a>
  <a href="https://pypi.org/project/humanagain/"><img alt="pypi" src="https://img.shields.io/pypi/v/humanagain"></a>
  <img alt="license" src="https://img.shields.io/badge/license-MIT-green">
</p>

<p align="center"><a href="README.en.md">English</a></p>

`humanagain`은 AI가 쓰거나 다듬은 초안을 선택한 프로파일(한국어 기술 블로그, 개인 에세이, 영문 매체 등)의 어휘, 리듬, 구조에 맞게 다시 쓰는 로컬 CLI 파이프라인

단일 프롬프트가 아니라 분할 → 규칙 기반 trim → 예시 검색 → LLM 재작성 → 다중 채점기 검증 → 표적 수정 루프를 거치며, 모든 수정은 검증하고 기록하고, 사실을 바꾸는 후보는 롤백

<details>
<summary><b>목차</b></summary>

- [실제 결과](#실제-결과)
- [기능](#기능)
- [빠른 시작](#빠른-시작)
- [동작 방식](#동작-방식)
- [프로파일 팩](#프로파일-팩)
- [CLI 레퍼런스](#cli-레퍼런스)
- [채점기](#채점기)
- [평가](#평가)
- [학습 채점기 학습](#학습-채점기-학습)
- [환경 변수](#환경-변수)
- [FAQ](#faq)
- [이런 용도에는 쓰지 마세요](#이런-용도에는-쓰지-마세요)
- [테스트](#테스트)

</details>

## 실제 결과

패키지에 포함된 공개 데모 코퍼스(`ko-demo`, 1921~1925년 발행 한국 근대 단편 5편, public-domain)로 바로 재현 가능

**입력**

> 결론적으로, 오래된 책을 읽는 것은 매우 의미 있는 일입니다. 우리는 흔히 새로운 정보가 더 가치 있다고 생각하지만, 오래된 이야기 속에는 시대를 넘어 변하지 않는 인간의 모습이 담겨 있습니다. 1936년에 발표된 소설은 오늘날에도 여전히 많은 독자에게 감동을 줍니다. 또한, 고전을 읽으면 당시의 언어와 문화를 이해할 수 있습니다. 요약하면, 오래된 책을 읽는 것은 단순한 취미가 아니라 우리 자신을 돌아보는 시간입니다.

**출력** (`ko-demo`, `--candidates 2`)

> 오래된 책을 읽는 일은 의미 있는 일이다. 새로운 정보가 더 가치 있다고 우리는 흔히 생각한다. 그러나 오래된 이야기 속에는 시대를 넘어 변하지 않는 인간의 모습이 담겨 있다. 1936년에 발표된 소설은 오늘날에도 여전히 많은 독자에게 감동을 준다. 고전을 읽으면 당시의 언어와 문화를 이해할 수 있다. 단순한 취미가 아니다, 오래된 책을 읽는 것은. 그것은 우리 자신을 돌아보는 시간이다.

- 블록 2/2 통과, 롤백 0, 2라운드
- trim으로 `매우`, `결론적으로,` 제거
- `요약하면` 삭제, `~하는 것이 중요합니다` 재작성
- `1936년` 보존, 예시 94개 검색 사용

## 기능

- **데이터로서의 프로파일 팩**: `profiles/<name>/`에 코퍼스, 문체 통계, 예시, 규칙, 선택적 학습 채점기 저장, `--profile`로 교체
- **AI 이전 기준일**: 기본 `2021-12-31`, 프로파일별 설정 가능
- **코퍼스 수집**: 로컬 파일, 사이트맵, RSS/Atom 피드, 단일 URL을 `corpus/`로 가져오기, 기준일 필터와 frontmatter 자동 생성
- **보호 구간**: 숫자와 단위(`100ms`), 날짜, 인용, URL, 고유명사, 부정 표현 추적, 재작성 결과와 대조
- **규칙 기반 trim**: 구 단위 규칙으로 군더더기와 상투 표현 제거, 보호 구간 미변경, 삭제마다 사유 기록
- **예시 검색**: 프로파일 코퍼스에서 현재 문단과 비슷한 실제 문단을 찾아 문체 참고로 투입
- **강한 재작성 제약**: 사실, 수치, 이름, 인용, 주장, 화자 태도 보존 필수, 새 구체적 사실 추가 금지
- **문서 패스**: 중복 문단 제거, 3개 이상 반복되는 문단 시작 표현 감지 후 해당 문단에 문서 피드백 전달
- **다중 채점기 검증**: 규칙 채점기(한국어 종결체, 영어 축약형과 수동태 비율 포함) + 학습 human-ness 채점기 + 결정적 의미 보존 검사(+선택적 LLM 심판)
- **표적 수정 루프**: 실패 블록만 재작성, 실패 항목을 모델 피드백으로 전달, best-of-N은 hard finding 없는 후보 우선, 의미가 바뀐 후보는 롤백
- **리포트**: 최종 글, 단어 diff, 블록별 점수, 남은 이슈, trim 로그, 문서 패스 로그, 구체성 경고
- **평가 하네스**: 보류 프로파일 문서로 AI 말투 평가셋 생성, 의미 보존율, 규칙 통과율, 수정 거리 측정, 하드 네거티브 수집과 재학습
- **OpenCode 연동**: 현재 세션 모델 자동 감지, `--model <provider>/<model-id>`로 명시 지정, 프로젝트 커맨드와 스킬 포함, 비밀 키는 저장소로 복사하지 않음

## 빠른 시작

### 1. 설치

저장소 데모와 개발 (데모 프로파일 포함):

```bash
git clone https://github.com/jeonjw85/humanagain.git
cd humanagain
uv sync
```

PyPI CLI 설치 (내 프로파일과 함께 사용):

```bash
uv tool install humanagain
humanagain --help
```

PyPI 패키지에는 기본 언어 규칙과 데모 프로파일(`ko-demo`, `en-demo`)이 포함되고, 첫 사용 시 `~/.cache/humanagain/profiles/`로 복사되어 쓰기 가능

### 2. 모델 연결

방법 A, 환경 변수

```bash
export HUMANAGAIN_LLM_BASE_URL="https://your-endpoint/v1"
export HUMANAGAIN_LLM_API_KEY="..."
export HUMANAGAIN_LLM_MODEL="your-model-id"
```

방법 B, OpenCode provider 재사용

```bash
--model <provider>/<model-id>
```

`--model`은 OpenCode 설정 파일(전역, 프로젝트 `opencode.json(c)`, `.opencode/`, `auth.json`, `{env:VAR}` 참조, provider `env` 목록)에서 `baseURL`, API 키, 모델 id 해석, 키는 실행 시에만 읽고 출력하거나 저장하지 않음

OpenCode 세션 안에서 실행하면 `--model`과 환경 변수가 없을 때 `OPENCODE_SESSION_ID`의 현재 모델 자동 감지

콘솔 스크립트 `uv run humanagain ...`도 동일하게 사용 가능 (`python -m humanagain`과 같은 명령)

### 3. 코퍼스 추가 (권장)

`profiles/<name>/corpus/`에 `.md` 또는 `.txt` 파일 배치, 파일 하나가 문서 하나, 앞부분 frontmatter로 기준일 필터에 쓸 연도 지정 가능

```markdown
---
title: "Some old post"
year: 2019
---

Body text
```

코퍼스 파일은 gitignore 대상, `profile.yaml`의 각 source에 `license` 선언: `own`, `public-domain`, `permissive`, `licensed`

`ingest` 명령으로 로컬 폴더, 사이트맵, RSS/Atom 피드, 단일 URL을 바로 가져오기 가능:

```bash
uv run humanagain ingest --profile profiles/ko-blog --source ./old-posts --license own
uv run humanagain ingest --profile profiles/ko-blog --source https://blog.example/sitemap.xml --license licensed
```

- `--source`: 로컬 파일/폴더, 사이트맵 URL, 피드 URL, 페이지 URL
- 발행일 메타데이터와 frontmatter 기준일을 읽어 cutoff 이전 글만 저장
- `--max-items N`, `--overwrite`, `--license` 옵션, 라이선스 기본값은 프로파일 첫 source 값
- 사이트맵 인덱스는 `post`가 들어간 하위 사이트맵을 우선 수집

코퍼스 없이도 규칙과 기본값만으로 재작성 가능, 단 프로파일 통계와 예시 검색은 생략

### 4. 실행

```bash
# style.json 생성 및 예시 인덱스 구축
uv run humanagain analyze --profile ko-demo

# 초안 재작성
uv run humanagain rewrite draft.md \
  --profile ko-demo \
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
  +- rule trim         보호 구간 밖의 안전한 군더더기와 상투 표현 삭제 (기록됨)
  +- retriever         프로파일 예시 인덱스에서 가까운 실제 사람 문단 top-k
  +- rewriter          스타일 스펙 + 예시 + 제약 + 채점기 피드백 -> 후보 1..N개
  +- critics           규칙 + 학습(soft) + 의미 보존
  +- controller        hard finding 없는 최선 후보 채택, 피드백 반영, max_rounds까지
  |                    재시도, 실패하거나 개선이 없으면 롤백
  +- report            최종 글 + diff + 점수 + 남은 이슈 + trim 로그
```

비산문 블록(`quote`, `code`, `table`, `frontmatter`)은 그대로 통과, 이미 규칙 채점기를 통과한 문단은 건너뜀, 재작성 후보는 이전 재작성본이 아니라 항상 원본 문단과 대조

## 프로파일 팩

```text
profiles/ko-techblog/
  profile.yaml          # 메타데이터, 기준일, 공격성, 코퍼스 출처, 라이선스
  rules.yaml            # 언어 기본 규칙 위에 덧씌우는 임계값과 패턴 오버라이드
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

`rules.yaml`은 내장 기본 규칙(`src/humanagain/rules/ko/base.yaml`, `src/humanagain/rules/en/base.yaml`) 위에 층을 쌓음

- `banned`: severity(`hard` 또는 `soft`), hint, `max_count`가 있는 패턴 규칙
- `fillers`, `hedges`, `connectors`, `endings`: 비율과 일관성 지표용 패턴 목록
- `thresholds`: 필드 단위 오버라이드, 비워 두면 `style.json` 백분위수와 기본값 사용
- `trim`: 공격성 단계와 사유가 있는 구 단위 삭제 규칙

코퍼스 문서는 문서 id 해시로 `train`(85%)과 `eval`(15%)에 결정적으로 분리, 문체 통계와 예시는 train만 사용

| 프로파일 | 언어 | 레지스터 | 코퍼스 |
|---|---|---|---|
| `ko-demo` | 한국어 | 고전 소설 | public-domain 5편(1921~1925년 발행), 패키지 내장 |
| `en-demo` | 영어 | 고전 소설 | public-domain 4편(1929년 이전 발행), 패키지 내장 |
| `ko-blog` | 한국어 | 개인 에세이 | 스켈레톤, 직접 추가 |
| `en-blog` | 영어 | 개인 에세이 | 스켈레톤, 직접 추가 |
| `ko-note` | 한국어 | 메모(음슴체) | 스켈레톤, 직접 추가 |
| `ko-book` | 한국어 | 도서 | 스켈레톤, 직접 추가 |
| `ko-business` | 한국어 | 업무 | 스켈레톤, 직접 추가 |
| `en-note` | 영어 | 메모 | 스켈레톤, 직접 추가 |
| `ko-techblog` | 한국어 | 설명글 | 로컬 수집 예시, licensed, git 미포함 |

프로파일 `profile.yaml`의 선택 키 `faithfulness_judge: true`면 선택적 LLM 의미 보존 심판을 항상 활성화

## CLI 레퍼런스

| 명령 | 용도 |
|---|---|
| `analyze --profile PATH` | `style.json` 계산 및 예시 인덱스 구축 |
| `rewrite DRAFT --profile PATH` | 초안 재작성, 글 또는 JSON 리포트 출력, `--review`로 수정 없이 리포트만 출력 |
| `eval --profile PATH --evalset PATH` | 의미 보존율, 규칙 통과율, 유사도 측정 |
| `prepare-evalset --profile PATH --out PATH` | eval 스플릿 문서로 AI 말투 평가셋 생성 |
| `ingest --profile PATH --source SRC` | 로컬 파일, 사이트맵, 피드, URL을 코퍼스로 가져오기 |
| `harvest-negatives --profile PATH --evalset PATH --out PATH` | 평가셋 재작성 결과를 하드 네거티브로 수집 |

### `rewrite` 옵션

| 옵션 | 기본값 | 설명 |
|---|---|---|
| `--mode rewrite\|trim-only` | `rewrite` | 전체 재작성 루프 또는 삭제 전용 LLM 패스 |
| `--aggression low\|medium\|high` | 프로파일 값 | 규칙 trim 강도 |
| `--candidates K` | `1` | 라운드당 후보 수 (best-of-N) |
| `--max-rounds N` | `2` | 블록당 최대 수정 라운드 |
| `--model PROVIDER/MODEL` | 없음 | OpenCode 설정에서 모델 해석 |
| `--out PATH` | stdout | 최종 글 파일 저장 |
| `--report PATH` | 없음 | JSON 리포트 저장 |
| `--report-md PATH` | 없음 | 마크다운 리포트 저장 |
| `--review` | 꺼짐 | 수정 없이 마크다운 리포트만 출력, `--out` 미생성 |

## 채점기

| 채점기 | 종류 | 검사 항목 |
|---|---|---|
| `rule` | 결정적 | 금지 구문, 군더더기와 hedging 비율, 접속사 반복, 문장 길이 변화, em dash 금지, 가운데 점 금지, 짧은 문장 연속 상한, 말줄임표 상한, 문장 시작 다양성, 3연 병렬 반복, 불릿 대칭, 한국어 종결체 혼용, 영어 축약형과 수동태 비율 |
| `learned` | 학습, soft | 문체 피처 + 임베딩 기반 "사람이 쓴 문단일 확률" |
| `faithfulness` | 결정적, 선택적 LLM 심판 | 보호 구간과 부정 표현 보존, 새 숫자, 날짜, 인용, URL, 고유명사 추가 금지 |

- hard finding(금지 구문, 의미 보존 위반)은 필수 수정, 고치지 못한 후보는 거부하거나 롤백
- soft finding은 피드백과 후보 순위에 사용, 의미 보존 후보 중 hard finding 없는 후보가 항상 우선
- info finding(예: "구체적 내용 없음")은 리포트 표시 전용, 구체성은 지어내지 않음
- 학습 채점기는 soft 신호 전용, 가중치 상한 0.25, 보류 평가 AUC 0.7 이상인 모델만 로드

## 평가

```bash
uv run humanagain prepare-evalset \
  --profile ko-demo --count 10 \
  --out evalset.jsonl

uv run humanagain eval \
  --profile ko-demo --evalset evalset.jsonl
```

`prepare-evalset`: 보류된 사람 문단을 LLM으로 흔한 AI 말투로 바꿔 평가셋 생성, `eval` 출력:

- `faithfulness_pass_rate`: 의미 보존 + 롤백 없음 샘플 비율
- `rule_pass_rate_before`, `rule_pass_rate_after`: 블록 단위 규칙 통과율
- `similarity_mean`: 초안과 최종 글의 토큰 유사도 (과수정 신호)

블라인드 사람 평가는 수동

### 학습 채점기 학습

```bash
uv run python -m humanagain.learned_train \
  --profile profiles/ko-techblog \
  --out profiles/ko-techblog/critic/model.json \
  --model <provider>/<model-id> \
  --max-positives 80
```

프로파일의 사람 문단 + AI 생성 음성 예시로 학습, 보류 평가 AUC 0.7 미만이면 `active: false`로 저장되고 파이프라인에서 무시

하드 네거티브 수집 후 재학습:

```bash
uv run humanagain harvest-negatives \
  --profile profiles/ko-techblog --evalset evalset.jsonl \
  --out negatives.jsonl

uv run python -m humanagain.learned_train \
  --profile profiles/ko-techblog \
  --out profiles/ko-techblog/critic/model.json \
  --max-positives 80 --hard-negatives negatives.jsonl
```

## 환경 변수

| 변수 | 용도 |
|---|---|
| `HUMANAGAIN_LLM_BASE_URL` | OpenAI 호환 base URL |
| `HUMANAGAIN_LLM_API_KEY` | API 키 |
| `HUMANAGAIN_LLM_MODEL` | 요청에 보낼 모델 id |
| `HUMANAGAIN_LLM_FALLBACK_BASE_URL` | 선택적 fallback 엔드포인트 |
| `HUMANAGAIN_LLM_FALLBACK_API_KEY` | 선택적 fallback API 키 |
| `HUMANAGAIN_LLM_FALLBACK_MODEL` | fallback provider용 모델 id |
| `HUMANAGAIN_EMBED_BASE_URL` | 선택적 OpenAI 호환 임베딩 엔드포인트 |
| `HUMANAGAIN_EMBED_API_KEY` | 임베딩 API 키 |
| `HUMANAGAIN_EMBED_MODEL` | 임베딩 모델 id |
| `HUMANAGAIN_FAITHFULNESS_JUDGE` | `1`이면 선택적 LLM 의미 보존 심판 활성화 |

임베딩 변수 없으면 결정적 로컬 해시 임베더 사용

## FAQ

**코퍼스 없이도 돌아가나**
- 돌아감, 규칙과 기본값만 사용, 프로파일 통계와 예시 검색은 생략

**과거 글을 그대로 따라 쓰나**
- 아님, 코퍼스는 문체 기준과 예시로만 사용, 내용은 초안에서만 가져오고 새 사실을 추가하면 롤백

**AI 탐지기 우회용인가**
- 아님, 목표는 사람이 자연스럽게 읽히는 글이지 분류기 통과가 아님

**불릿 목록이 자꾸 롤백되던데**
- `bullet_symmetry_cv_max`가 너무 높으면 사람 목록도 걸림, `ko-techblog`는 코퍼스 분포 기준 `0.08`

**모델은 어떻게 붙이나**
- 환경 변수 3개, `--model <provider>/<model-id>`, 또는 OpenCode 세션 안에서 현재 모델 자동 감지

**코퍼스는 어떻게 넣나**
- 바로 테스트하려면 저장소에 포함된 `ko-demo` 사용 (`analyze` 후 `rewrite`)
- 내 말투 프로파일은 로컬 폴더, 사이트맵, RSS/Atom 피드, 단일 URL을 `ingest` 명령으로 가져오기, 또는 `profiles/<name>/corpus/`에 직접 복사

## 이런 용도에는 쓰지 마세요

- **AI 탐지기 우회용 금지**: 목표는 사람이 자연스럽게 읽히는 글이지 분류기 통과가 아님
- **내용을 채워주지는 않음**: 초안에 구체적 소재가 없으면 말투만 사람 같고 속은 비어 보임, 파이프라인은 이를 표시만 하고 지어내지 않음
- **문서 패스는 휴리스틱**: 중복 문단 제거와 반복 문단 시작 표현 감지만 수행, 전체 글 구조를 새로 쓰지는 않음
- **한국어 고유명사 감지는 제한적**: 결정적 검사는 ASCII 대문자 고유명사만 감지, 엄격한 검사는 `faithfulness_judge: true` 또는 환경 변수로 LLM 심판 활성화
- **학습 채점기는 데이터 필요**: 작은 코퍼스는 설계상 AUC 게이트를 통과하지 못함
- **코퍼스 라이선스는 사용자 책임**: licensed 코퍼스는 로컬에만 두고 커밋하지 않음

## 테스트

```bash
uv run pytest -q
```

분할, 프로파일 로딩, 코퍼스 분석, trim, 임베딩, 검색, provider 재시도와 fallback, 재작성, 모든 채점기, 컨트롤러 동작, 리포트, CLI 흐름, 평가, 학습 채점기 학습과 게이트 검증
