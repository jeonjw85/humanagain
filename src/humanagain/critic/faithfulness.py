import json
import re
from collections import Counter
from dataclasses import dataclass

from humanagain.models import BlockKind, Finding, Paragraph
from humanagain.providers import LLMProvider, LLMRequest, ProviderError
from humanagain.splitter import extract_protected

NEGATION_PATTERN = r"않|없|못|아니|\bnot\b(?!\s+(?:just|only)\b)|\bnever\b|\bno\b|\bwithout\b|n't"
_NEG_RE = re.compile(NEGATION_PATTERN)
_HEADING_MARK_RE = re.compile(r"^#{1,6}\s+\S")
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+\S")


def _count_list_items(text: str) -> int:
    return sum(1 for line in text.splitlines() if _LIST_ITEM_RE.match(line))


def structure_preserved(block_kind: BlockKind, original_text: str, candidate_text: str) -> bool:
    if block_kind == "heading":
        orig = original_text.lstrip()
        if orig.startswith("#"):
            return bool(_HEADING_MARK_RE.match(candidate_text.lstrip()))
        return True
    if block_kind == "list":
        orig_count = _count_list_items(original_text)
        if orig_count == 0:
            return True
        first_nonempty = next(
            (line for line in candidate_text.splitlines() if line.strip()), ""
        )
        return bool(_LIST_ITEM_RE.match(first_nonempty)) and _count_list_items(candidate_text) == orig_count
    return True

_JUDGE_SYSTEM = (
    "원문의 주장과 사실이 수정문에 그대로 보존되었는지, 새로운 구체적 사실이 추가되지 않았는지 판정하라. "
    'JSON만 출력: {"preserved": true|false, "reason": "..."}'
)


@dataclass(frozen=True)
class FaithfulnessResult:
    passed: bool
    findings: tuple[Finding, ...]


def _norm(text: str) -> str:
    return " ".join(text.split())


def check_faithfulness(original: Paragraph, revised_text: str) -> FaithfulnessResult:
    findings: list[Finding] = []
    norm_revised = _norm(revised_text)
    norm_original = _norm(original.text)

    for p in original.protected:
        if _norm(p.text) not in norm_revised:
            findings.append(Finding(
                type="missing_protected",
                message=f"보호 대상 누락({p.kind}): {p.text}",
                severity="hard",
                hint="원문의 수치·고유명사·인용·날짜를 그대로 유지하세요",
                span=p.span,
                text=p.text,
            ))

    for p in extract_protected(revised_text):
        if p.kind in ("number", "date", "quote", "url", "entity") and _norm(p.text) not in norm_original:
            findings.append(Finding(
                type="added_detail",
                message=f"원문에 없는 구체적 디테일 추가: {p.text}",
                severity="hard",
                hint="새로운 구체적 사실이나 디테일을 추가하지 마세요",
                span=p.span,
                text=p.text,
            ))

    orig_cues = Counter(_NEG_RE.findall(original.text))
    rev_cues = Counter(_NEG_RE.findall(revised_text))
    for cue, count in orig_cues.items():
        if rev_cues.get(cue, 0) < count:
            findings.append(Finding(
                type="negation_drift",
                message=f"부정 표현 누락: {cue}",
                severity="hard",
                hint="부정 표현을 유지하세요",
                text=cue,
            ))

    return FaithfulnessResult(passed=len(findings) == 0, findings=tuple(findings))


def _parse_judge_json(raw: str) -> dict:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("judge output is not an object")
    return data


class FaithfulnessJudge:
    def __init__(self, provider: LLMProvider, model: str):
        self.provider = provider
        self.model = model

    def judge(self, original: str, revised: str) -> FaithfulnessResult:
        messages = [
            {"role": "system", "content": _JUDGE_SYSTEM},
            {"role": "user", "content": f"[원문]\n{original}\n\n[수정문]\n{revised}"},
        ]
        try:
            results = self.provider.complete(LLMRequest(
                messages=messages, model=self.model, temperature=0.0, n=1
            ))
            if not results:
                raise ProviderError("empty judge response")
            data = _parse_judge_json(results[0])
            preserved = data.get("preserved")
            if preserved is True:
                return FaithfulnessResult(True, ())
            if preserved is False:
                reason = str(data.get("reason") or "의미가 보존되지 않았습니다")
                return FaithfulnessResult(False, (Finding(
                    type="judge_rejected",
                    message=reason,
                    severity="hard",
                    hint="원문의 주장과 사실을 그대로 유지하세요",
                ),))
            raise ValueError("missing 'preserved' key")
        except (ProviderError, ValueError, TypeError, json.JSONDecodeError) as exc:
            return FaithfulnessResult(False, (Finding(
                type="judge_error",
                message=f"의미 보존 심판 실패: {exc}",
                severity="hard",
                hint="심판 응답을 해석할 수 없어 롤백합니다",
            ),))
