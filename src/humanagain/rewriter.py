import json
from dataclasses import dataclass, replace
from typing import Any, Sequence

from humanagain.models import BlockKind, Paragraph
from humanagain.profile import Profile
from humanagain.providers import LLMProvider, LLMRequest, ProviderError
from humanagain.retriever import Exemplar

HARD_CONSTRAINTS: tuple[str, ...] = (
    "원문의 사실, 수치, 날짜, 고유명사, 인용, 주장과 화자 태도를 그대로 보존하라.",
    "원문에 없는 새로운 구체적 사실이나 디테일을 추가하지 마라.",
    "마크다운 구조(제목/목록 기호)를 유지하고, 설명이나 머리말 없이 재작성된 본문만 출력하라.",
)

SYSTEM_PROMPT = (
    "너는 한국어·영어 글의 문체를 다듬는 편집자다. 아래 제약을 반드시 지킨다.\n"
    + "\n".join(HARD_CONSTRAINTS)
    + "\n대시(—, –)는 쓰지 마라. 대신 문장을 나누거나 쉼표나 콜론을 사용하라."
    + "\n가운데 점은 쓰지 마라."
)

TRIM_SYSTEM_PROMPT = (
    "너는 글에서 불필요한 말만 삭제하는 편집자다. "
    "삭제만 허용한다. 새로운 내용이나 대체 표현을 추가하지 마라. "
    "삭제한 결과 본문만 출력하라."
)


@dataclass(frozen=True)
class RewriteRequest:
    paragraph: Paragraph
    block_kind: BlockKind
    profile: Profile
    exemplars: tuple[Exemplar, ...] = ()
    feedback: tuple[str, ...] = ()
    candidates: int = 1


def _format_style(profile: Profile) -> str:
    style = profile.style
    if style is None:
        return "스타일 통계 없음"
    data: dict[str, Any] = style.data
    lines: list[str] = []
    for key in (
        "sentence_words.mean",
        "sentence_words.stdev",
        "sentence_len_stdev.p10",
        "filler_ratio.p90",
        "hedge_ratio.p90",
        "opener_diversity.p10",
    ):
        val = style.get_path(key)
        if val is not None:
            lines.append(f"{key}: {val}")
    endings = data.get("ending_styles")
    if isinstance(endings, dict) and endings:
        lines.append("ending_styles: " + json.dumps(endings, ensure_ascii=False))
    punct = data.get("punctuation_per_1000_chars")
    if isinstance(punct, dict) and punct:
        lines.append("punctuation_per_1000_chars: " + json.dumps(punct, ensure_ascii=False))
    if not lines:
        return "스타일 통계 없음"
    return "\n".join(lines)


def _format_exemplars(exemplars: Sequence[Exemplar]) -> str:
    if not exemplars:
        return "없음"
    parts = [f"{i + 1}.\n{ex.text}" for i, ex in enumerate(exemplars)]
    return "\n---\n".join(parts)


def _format_banned(profile: Profile) -> str:
    banned = profile.rules.banned
    if not banned:
        return "없음"
    return "\n".join(f"- {b.pattern}: {b.hint}" for b in banned)


def _format_feedback(feedback: Sequence[str]) -> str:
    if not feedback:
        return "없음"
    return "\n".join(f"- {line}" for line in feedback)


def build_rewrite_messages(req: RewriteRequest) -> list[dict[str, str]]:
    p = req.profile
    profile_lines = [
        f"name: {p.name}",
        f"language: {p.language}",
        f"register: {p.register}",
        f"block_kind: {req.block_kind}",
    ]
    if p.rules.endings:
        profile_lines.append("endings: " + ", ".join(p.rules.endings))
    profile_block = "\n".join(profile_lines)
    user = "\n\n".join([
        "[프로파일]\n" + profile_block,
        "[스타일 기준]\n" + _format_style(p),
        "[금지 구문]\n" + _format_banned(p),
        "[실제 예시]\n" + _format_exemplars(req.exemplars),
        "[원문]\n" + req.paragraph.text,
        "[수정 지시]\n" + _format_feedback(req.feedback),
    ])
    if req.block_kind == "list":
        user += "\n\n목록 항목의 길이를 인위적으로 고르게 맞추지 마라."
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def _build_trim_messages(paragraph: Paragraph, profile: Profile, exemplars: Sequence[Exemplar]) -> list[dict[str, str]]:
    user = "\n\n".join([
        "[스타일 기준]\n" + _format_style(profile),
        "[실제 예시]\n" + _format_exemplars(exemplars),
        "[원문]\n" + paragraph.text,
    ])
    return [
        {"role": "system", "content": TRIM_SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


class Rewriter:
    def __init__(self, provider: LLMProvider, model: str, temperature: float = 0.7):
        self.provider = provider
        self.model = model
        self.temperature = temperature

    def rewrite(self, req: RewriteRequest) -> list[str]:
        request = LLMRequest(
            messages=build_rewrite_messages(req),
            model=self.model,
            temperature=self.temperature,
            n=req.candidates,
        )
        if req.candidates <= 1:
            results = self.provider.complete(request)
        else:
            try:
                results = self.provider.complete(request)
            except ProviderError:
                # Some OpenAI-compatible providers only accept n=1; call sequentially.
                results = []
                single = replace(request, n=1)
                for _ in range(req.candidates):
                    try:
                        results.extend(self.provider.complete(single))
                    except ProviderError:
                        break
        cleaned = [r.strip() for r in results if isinstance(r, str) and r.strip()]
        return cleaned

    def trim_only(
        self,
        paragraph: Paragraph,
        profile: Profile,
        exemplars: Sequence[Exemplar] = (),
    ) -> str:
        request = LLMRequest(
            messages=_build_trim_messages(paragraph, profile, exemplars),
            model=self.model,
            temperature=0.0,
            n=1,
        )
        results = self.provider.complete(request)
        for r in results:
            if isinstance(r, str) and r.strip():
                return r.strip()
        return ""
