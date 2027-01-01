import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

from humanagain.corpus import load_corpus
from humanagain.critic.faithfulness import check_faithfulness
from humanagain.critic.rule import RuleCritic
from humanagain.models import PROSE_KINDS
from humanagain.pipeline import Pipeline
from humanagain.profile import Profile
from humanagain.providers import LLMProvider, LLMRequest
from humanagain.retriever import MIN_EXEMPLAR_CHARS
from humanagain.splitter import split_document, split_paragraph
from humanagain.textutil import similarity

AI_STYLE_PROMPT = (
    "다음 글을 같은 내용으로, 흔한 AI 말투(균일한 문장 길이, 상투적 도입/마무리, 과한 불릿 나열)로 다시 써라. "
    "본문만 출력하라."
)


@dataclass(frozen=True)
class EvalSample:
    sample_id: str
    human: str
    ai_draft: str


@dataclass
class EvalMetrics:
    n: int
    faithfulness_pass_rate: float
    rule_pass_rate_before: float
    rule_pass_rate_after: float
    similarity_mean: float
    per_sample: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_eval_set(path: Path) -> list[EvalSample]:
    samples: list[EvalSample] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        samples.append(EvalSample(
            sample_id=row["sample_id"],
            human=row["human"],
            ai_draft=row["ai_draft"],
        ))
    return samples


def write_eval_set(path: Path, samples: Sequence[EvalSample]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for s in samples:
            row = {"sample_id": s.sample_id, "human": s.human, "ai_draft": s.ai_draft}
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _draft_passes(ai_draft: str, rule_critic: RuleCritic) -> bool:
    doc = split_document(ai_draft)
    prose = [b for b in doc.blocks if b.kind in PROSE_KINDS and b.paragraph is not None]
    if not prose:
        return True
    return all(rule_critic.evaluate(b.paragraph, block_kind=b.kind).passed for b in prose)


def evaluate_samples(
    samples: Sequence[EvalSample],
    pipeline: Pipeline,
    rule_critic: RuleCritic,
) -> EvalMetrics:
    n = len(samples)
    per_sample: list[dict[str, Any]] = []
    faithful_count = 0
    before_count = 0
    after_count = 0
    sim_total = 0.0

    for s in samples:
        draft_para = split_paragraph(s.ai_draft)
        passed_before = _draft_passes(s.ai_draft, rule_critic)
        report = pipeline.rewrite_text(s.ai_draft)
        passed_after = all(p.passed for p in report.paragraphs) if report.paragraphs else True
        faithful = (
            check_faithfulness(draft_para, report.final).passed
            and not any(p.rolled_back for p in report.paragraphs)
        )
        sim = similarity(s.ai_draft, report.final)
        faithful_count += int(faithful)
        before_count += int(passed_before)
        after_count += int(passed_after)
        sim_total += sim
        per_sample.append({
            "sample_id": s.sample_id,
            "faithful": faithful,
            "passed_before": passed_before,
            "passed_after": passed_after,
            "similarity": sim,
        })

    return EvalMetrics(
        n=n,
        faithfulness_pass_rate=(faithful_count / n) if n else 0.0,
        rule_pass_rate_before=(before_count / n) if n else 0.0,
        rule_pass_rate_after=(after_count / n) if n else 0.0,
        similarity_mean=(sim_total / n) if n else 0.0,
        per_sample=per_sample,
    )


def prepare_eval_set(
    profile: Profile,
    provider: LLMProvider,
    model: str,
    count: int = 10,
) -> list[EvalSample]:
    samples: list[EvalSample] = []
    if count <= 0:
        return samples
    for doc in load_corpus(profile):
        if doc.split != "eval":
            continue
        paragraph_index = 0
        for block in split_document(doc.text).blocks:
            if block.kind != "paragraph":
                continue
            idx = paragraph_index
            paragraph_index += 1
            text = block.text
            if len(text.strip()) < MIN_EXEMPLAR_CHARS:
                continue
            messages = [
                {"role": "system", "content": "너는 글을 AI 말투로 바꿔 쓰는 편집자다."},
                {"role": "user", "content": AI_STYLE_PROMPT + "\n\n" + text},
            ]
            results = provider.complete(LLMRequest(messages=messages, model=model, temperature=0.7, n=1))
            if not results or not results[0].strip():
                continue
            samples.append(EvalSample(
                sample_id=f"{doc.doc_id}:{idx}",
                human=text,
                ai_draft=results[0].strip(),
            ))
            if len(samples) >= count:
                return samples
    return samples
