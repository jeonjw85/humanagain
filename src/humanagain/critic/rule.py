import re

from humanagain.metrics import ParagraphMetrics, compute_metrics
from humanagain.models import BlockKind, CriticResult, Finding, Paragraph, Severity, Span
from humanagain.profile import Profile

_DEFAULT_STDEV_MIN = 4.0
_DEFAULT_FILLER_MAX = 0.02
_DEFAULT_HEDGE_MAX = 0.02
_DEFAULT_OPENER_MIN = 0.6
_SEVERITY_RANK: dict[str, int] = {"info": 0, "soft": 1, "hard": 2}


class RuleCritic:
    name = "rule"

    def __init__(self, profile: Profile):
        self.profile = profile

    def _effective(self, explicit: float | None, style_key: str, default: float) -> float:
        if explicit is not None:
            return float(explicit)
        if self.profile.style is not None:
            v = self.profile.style.get_path(style_key)
            if v is not None:
                return v
        return default

    def _effective_optional(self, explicit: float | None, style_key: str) -> float | None:
        if explicit is not None:
            return float(explicit)
        if self.profile.style is not None:
            return self.profile.style.get_path(style_key)
        return None

    def evaluate(
        self,
        paragraph: Paragraph,
        *,
        block_kind: BlockKind = "paragraph",
    ) -> CriticResult:
        rules = self.profile.rules
        th = rules.thresholds
        language = self.profile.language
        metrics: ParagraphMetrics = compute_metrics(paragraph, language, rules, block_kind=block_kind)
        text = paragraph.text

        stdev_min = self._effective(th.sentence_len_stdev_min, "sentence_len_stdev.p10", _DEFAULT_STDEV_MIN)
        filler_max = self._effective(th.filler_ratio_max, "filler_ratio.p90", _DEFAULT_FILLER_MAX)
        hedge_max = self._effective(th.hedge_ratio_max, "hedge_ratio.p90", _DEFAULT_HEDGE_MAX)
        opener_min = self._effective(th.opener_diversity_min, "opener_diversity.p10", _DEFAULT_OPENER_MIN)

        checks: list[tuple[bool, Finding | None]] = []

        for rule in rules.banned:
            matches = list(re.finditer(rule.pattern, text))
            count = len(matches)
            if count > rule.max_count:
                first = matches[0]
                checks.append((False, Finding(
                    type="banned_phrase",
                    message=f"금지 구문 '{first.group(0)}' {count}회",
                    severity=rule.severity,
                    hint=rule.hint,
                    span=Span(first.start(), first.end()),
                    text=first.group(0),
                    metric=f"banned:{rule.pattern}",
                    observed=float(count),
                    expected=(None, float(rule.max_count)),
                )))
            else:
                checks.append((True, None))

        if metrics.filler_ratio > filler_max:
            checks.append((False, Finding(
                type="filler_ratio",
                message=f"군더더기 비율이 높습니다 ({metrics.filler_ratio:.3f} > {filler_max:.3f})",
                severity="soft",
                hint="군더더기 부사를 줄이세요",
                metric="filler_ratio",
                observed=metrics.filler_ratio,
                expected=(None, filler_max),
            )))
        else:
            checks.append((True, None))

        if metrics.hedge_ratio > hedge_max:
            checks.append((False, Finding(
                type="hedge_ratio",
                message=f"hedging 비율이 높습니다 ({metrics.hedge_ratio:.3f} > {hedge_max:.3f})",
                severity="soft",
                hint="불필요한 hedging을 줄이세요",
                metric="hedge_ratio",
                observed=metrics.hedge_ratio,
                expected=(None, hedge_max),
            )))
        else:
            checks.append((True, None))

        for pattern, count in metrics.connector_counts.items():
            if count > th.connector_repeat_max:
                checks.append((False, Finding(
                    type="connector_repeat",
                    message=f"접속사 '{pattern}' 반복 {count}회",
                    severity="soft",
                    hint="접속사 반복을 줄이세요",
                    text=pattern,
                    metric="connector_repeat",
                    observed=float(count),
                    expected=(None, float(th.connector_repeat_max)),
                )))
            else:
                checks.append((True, None))

        if metrics.middle_dot_count > th.middle_dot_max_count:
            checks.append((False, Finding(
                type="middle_dot",
                message=f"가운데 점(·)이 {metrics.middle_dot_count}회",
                severity="soft",
                hint="가운데 점 대신 쉼표나 접속 표현으로",
                metric="middle_dot_count",
                observed=float(metrics.middle_dot_count),
                expected=(None, float(th.middle_dot_max_count)),
            )))
        else:
            checks.append((True, None))

        if language == "en":
            contraction_min = self._effective_optional(
                th.contraction_ratio_min, "contraction_ratio.p10"
            )
            if contraction_min is not None:
                if metrics.contraction_ratio < contraction_min:
                    checks.append((False, Finding(
                        type="contraction_ratio",
                        message=f"축약형이 적습니다 (비율 {metrics.contraction_ratio:.3f} < {contraction_min:.3f})",
                        severity="soft",
                        hint="축약형을 자연스럽게 사용하세요",
                        metric="contraction_ratio",
                        observed=metrics.contraction_ratio,
                        expected=(contraction_min, None),
                    )))
                else:
                    checks.append((True, None))
            passive_max = self._effective_optional(
                th.passive_ratio_max, "passive_ratio.p90"
            )
            if passive_max is not None:
                if metrics.passive_ratio > passive_max:
                    checks.append((False, Finding(
                        type="passive_ratio",
                        message=f"수동태가 많습니다 (비율 {metrics.passive_ratio:.3f} > {passive_max:.3f})",
                        severity="soft",
                        hint="능동태로 바꾸세요",
                        metric="passive_ratio",
                        observed=metrics.passive_ratio,
                        expected=(None, passive_max),
                    )))
                else:
                    checks.append((True, None))

        if block_kind == "paragraph":
            if metrics.sentence_len_stdev < stdev_min:
                checks.append((False, Finding(
                    type="sentence_len_stdev",
                    message=f"문장 길이 변화가 부족합니다 (표준편차 {metrics.sentence_len_stdev:.2f} < {stdev_min:.2f})",
                    severity="soft",
                    hint="문장 길이를 더 변화 있게",
                    metric="sentence_len_stdev",
                    observed=metrics.sentence_len_stdev,
                    expected=(stdev_min, None),
                )))
            else:
                checks.append((True, None))

            if metrics.em_dash_count > th.em_dash_max_count:
                checks.append((False, Finding(
                    type="em_dash",
                    message=f"대시가 너무 많습니다 ({metrics.em_dash_count}회)",
                    severity="soft",
                    hint="대시를 줄이세요",
                    metric="em_dash_count",
                    observed=float(metrics.em_dash_count),
                    expected=(None, float(th.em_dash_max_count)),
                )))
            else:
                checks.append((True, None))

            if metrics.ellipsis_count > th.ellipsis_max_count:
                checks.append((False, Finding(
                    type="ellipsis",
                    message=f"말줄임표가 너무 많습니다 ({metrics.ellipsis_count}회)",
                    severity="soft",
                    hint="말줄임표를 줄이세요",
                    metric="ellipsis_count",
                    observed=float(metrics.ellipsis_count),
                    expected=(None, float(th.ellipsis_max_count)),
                )))
            else:
                checks.append((True, None))

            if metrics.sentence_count >= 3:
                if metrics.opener_diversity < opener_min:
                    checks.append((False, Finding(
                        type="opener_diversity",
                        message=f"문장 시작이 단조롭습니다 ({metrics.opener_diversity:.2f} < {opener_min:.2f})",
                        severity="soft",
                        hint="문장 시작 방식을 다양하게",
                        metric="opener_diversity",
                        observed=metrics.opener_diversity,
                        expected=(opener_min, None),
                    )))
                else:
                    checks.append((True, None))

            if metrics.tricolon_count > th.tricolon_max_count:
                checks.append((False, Finding(
                    type="tricolon",
                    message=f"3연 병렬이 많습니다 ({metrics.tricolon_count}회)",
                    severity="soft",
                    hint="병렬 나열을 줄이세요",
                    metric="tricolon_count",
                    observed=float(metrics.tricolon_count),
                    expected=(None, float(th.tricolon_max_count)),
                )))
            else:
                checks.append((True, None))

            if metrics.short_sentence_run > th.short_sentence_run_max:
                checks.append((False, Finding(
                    type="short_sentence_run",
                    message=f"짧은 문장이 연달아 {metrics.short_sentence_run}개 이어집니다",
                    severity="soft",
                    hint="짧은 문장을 연달아 끊지 말고 자연스럽게 이어 쓰세요",
                    metric="short_sentence_run",
                    observed=float(metrics.short_sentence_run),
                    expected=(None, float(th.short_sentence_run_max)),
                )))
            else:
                checks.append((True, None))

            if language == "ko":
                mixed = [e for e, c in metrics.ending_styles.items() if c >= th.ending_mix_min_each]
                if len(mixed) >= 2:
                    checks.append((False, Finding(
                        type="ending_mix",
                        message=f"종결체가 섞여 있습니다 ({', '.join(mixed)})",
                        severity="soft",
                        hint="한 문단 안에서 종결체를 일관되게",
                        metric="ending_mix",
                        observed=float(len(mixed)),
                        expected=(None, 1.0),
                    )))
                else:
                    checks.append((True, None))
        elif block_kind == "list":
            if metrics.bullet_symmetry_cv is not None and metrics.bullet_symmetry_cv < th.bullet_symmetry_cv_max:
                checks.append((False, Finding(
                    type="bullet_symmetry",
                    message=f"목록 항목 길이가 지나치게 고릅니다 (CV {metrics.bullet_symmetry_cv:.2f})",
                    severity="soft",
                    hint="항목 길이를 고르게 다듬지 말고 자연스럽게",
                    metric="bullet_symmetry_cv",
                    observed=metrics.bullet_symmetry_cv,
                    expected=(th.bullet_symmetry_cv_max, None),
                )))
            else:
                checks.append((True, None))

        findings = [f for ok, f in checks if not ok and f is not None]
        if block_kind == "paragraph" and not paragraph.protected:
            findings.append(Finding(
                type="no_concrete_detail",
                message="구체적 수치·고유명사·인용이 없습니다",
                severity="info",
                hint="구체적 수치·고유명사·인용이 없습니다(표시만 함)",
                metric="no_concrete_detail",
            ))

        hard_soft = [f for f in findings if f.severity in ("hard", "soft")]
        passed = not hard_soft
        severity: Severity = "info"
        if hard_soft:
            severity = max((f.severity for f in hard_soft), key=lambda s: _SEVERITY_RANK[s])
        total = len(checks)
        failed = sum(1 for ok, _ in checks if not ok)
        score = 1.0 if total == 0 else (total - failed) / total

        return CriticResult(
            critic=self.name,
            target="paragraph",
            severity=severity,
            passed=passed,
            score=score,
            findings=findings,
            metrics={
                "sentence_count": float(metrics.sentence_count),
                "word_count": float(metrics.word_count),
                "sentence_len_stdev": metrics.sentence_len_stdev,
                "filler_ratio": metrics.filler_ratio,
                "hedge_ratio": metrics.hedge_ratio,
                "opener_diversity": metrics.opener_diversity,
            },
        )
