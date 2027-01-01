from dataclasses import dataclass
from typing import Literal, Sequence

from humanagain.critic.base import Critic
from humanagain.critic.faithfulness import (
    FaithfulnessJudge,
    check_faithfulness,
    structure_preserved,
)
from humanagain.critic.rule import RuleCritic
from humanagain.models import BlockKind, CriticResult, Finding, Paragraph
from humanagain.profile import Profile
from humanagain.providers import ProviderError
from humanagain.retriever import ExemplarIndex
from humanagain.rewriter import RewriteRequest, Rewriter
from humanagain.splitter import split_paragraph

MAX_LEARNED_WEIGHT = 0.25


@dataclass(frozen=True)
class RewriteConfig:
    mode: Literal["rewrite", "trim-only"] = "rewrite"
    aggression: Literal["low", "medium", "high"] | None = None
    candidates: int = 1
    max_rounds: int = 2
    use_learned: bool = False
    learned_weight: float = 0.25
    similarity_abort: float = 0.98
    max_feedback_items: int = 5


@dataclass
class ParagraphOutcome:
    block_index: int
    input_text: str
    final: str
    rounds: int
    rolled_back: bool
    passed: bool
    score: float
    remaining_findings: list[Finding]
    critic_result: CriticResult | None


def feedback_from(result: CriticResult, limit: int = 5) -> list[str]:
    if limit <= 0:
        return []
    lines: list[str] = []
    for f in result.findings:
        if f.severity not in ("hard", "soft"):
            continue
        lines.append(f"{f.message} ({f.hint})" if f.hint else f.message)
        if len(lines) >= limit:
            break
    return lines


def combined_score(rule_result: CriticResult, learned_result: CriticResult | None, learned_weight: float) -> float:
    if learned_result is None:
        return rule_result.score
    return rule_result.score + min(learned_weight, MAX_LEARNED_WEIGHT) * learned_result.score


def _has_hard(rule_result: CriticResult) -> bool:
    return any(f.severity == "hard" for f in rule_result.findings)


class Controller:
    def __init__(
        self,
        *,
        rewriter: Rewriter,
        rule_critic: RuleCritic,
        profile: Profile,
        config: RewriteConfig,
        index: ExemplarIndex | None = None,
        learned_critic: Critic | None = None,
        judge: FaithfulnessJudge | None = None,
    ):
        self.rewriter = rewriter
        self.rule_critic = rule_critic
        self.profile = profile
        self.config = config
        self.index = index
        self.learned_critic = learned_critic
        self.judge = judge

    def _learned(self, paragraph: Paragraph, block_kind: BlockKind) -> CriticResult | None:
        if not (self.config.use_learned and self.learned_critic is not None):
            return None
        return self.learned_critic.evaluate(paragraph, block_kind=block_kind)

    def _is_faithful(
        self,
        original: Paragraph,
        candidate: str,
        block_kind: BlockKind = "paragraph",
    ) -> bool:
        if not structure_preserved(block_kind, original.text, candidate):
            return False
        if not check_faithfulness(original, candidate).passed:
            return False
        if self.judge is not None and not self.judge.judge(original.text, candidate).passed:
            return False
        return True

    def process_paragraph(
        self,
        block_index: int,
        paragraph: Paragraph,
        *,
        block_kind: BlockKind = "paragraph",
        extra_feedback: Sequence[str] = (),
    ) -> ParagraphOutcome:
        baseline = self.rule_critic.evaluate(paragraph, block_kind=block_kind)

        if self.config.mode == "rewrite" and baseline.passed and not extra_feedback:
            return ParagraphOutcome(
                block_index=block_index,
                input_text=paragraph.text,
                final=paragraph.text,
                rounds=0,
                rolled_back=False,
                passed=True,
                score=baseline.score,
                remaining_findings=list(baseline.findings),
                critic_result=baseline,
            )

        if self.config.mode == "trim-only":
            exemplars = self.index.search(paragraph.text) if self.index is not None else []
            try:
                revised = self.rewriter.trim_only(paragraph, self.profile, exemplars)
            except ProviderError:
                revised = ""
            ok = bool(revised) and self._is_faithful(paragraph, revised, block_kind)
            if not ok:
                return ParagraphOutcome(
                    block_index=block_index,
                    input_text=paragraph.text,
                    final=paragraph.text,
                    rounds=1,
                    rolled_back=True,
                    passed=baseline.passed,
                    score=baseline.score,
                    remaining_findings=list(baseline.findings),
                    critic_result=baseline,
                )
            result = self.rule_critic.evaluate(split_paragraph(revised), block_kind=block_kind)
            return ParagraphOutcome(
                block_index=block_index,
                input_text=paragraph.text,
                final=revised,
                rounds=1,
                rolled_back=False,
                passed=result.passed,
                score=result.score,
                remaining_findings=list(result.findings),
                critic_result=result,
            )

        weight = self.config.learned_weight
        best_text = paragraph.text
        best_rule = baseline
        best_combined = combined_score(baseline, self._learned(paragraph, block_kind), weight)
        best_clean = 0 if _has_hard(baseline) else 1
        current_text = paragraph.text
        current_result = baseline
        seen = {paragraph.text}
        attempts = 0

        for _ in range(self.config.max_rounds):
            attempts += 1
            feedback = (
                list(extra_feedback)
                + feedback_from(current_result, self.config.max_feedback_items)
            )[: self.config.max_feedback_items]
            exemplars = tuple(self.index.search(current_text)) if self.index is not None else ()
            req = RewriteRequest(
                paragraph=split_paragraph(current_text),
                block_kind=block_kind,
                profile=self.profile,
                exemplars=exemplars,
                feedback=tuple(feedback),
                candidates=self.config.candidates,
            )
            try:
                candidates = self.rewriter.rewrite(req)
            except ProviderError:
                candidates = []
            if not candidates:
                break

            scored: list[tuple[int, float, str, Paragraph, CriticResult]] = []
            for cand in candidates:
                if not cand.strip():
                    continue
                if not self._is_faithful(paragraph, cand, block_kind):
                    continue
                cand_para = split_paragraph(cand)
                rule = self.rule_critic.evaluate(cand_para, block_kind=block_kind)
                learned = self._learned(cand_para, block_kind)
                clean = 0 if _has_hard(rule) else 1
                scored.append((clean, combined_score(rule, learned, weight), cand, cand_para, rule))
            if not scored:
                break

            chosen = scored[0]
            for item in scored[1:]:
                if (item[0], item[1]) > (chosen[0], chosen[1]):
                    chosen = item
            clean, score, text, _, rule = chosen
            improved = (clean > best_clean) or (
                clean == best_clean and score > best_combined + 1e-9
            )
            changed_for_doc = (
                bool(extra_feedback)
                and clean == best_clean
                and score >= best_combined - 1e-9
                and text != best_text
            )
            if not (improved or changed_for_doc) or text in seen:
                break

            best_text = text
            best_rule = rule
            best_combined = score
            best_clean = clean
            seen.add(text)
            current_text = text
            current_result = rule
            if rule.passed:
                break

        return ParagraphOutcome(
            block_index=block_index,
            input_text=paragraph.text,
            final=best_text,
            rounds=attempts,
            rolled_back=(attempts > 0 and best_text == paragraph.text),
            passed=best_rule.passed,
            score=best_rule.score,
            remaining_findings=list(best_rule.findings),
            critic_result=best_rule,
        )
