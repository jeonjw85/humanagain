import pytest

from humanagain.controller import Controller, RewriteConfig, combined_score, feedback_from
from humanagain.critic.rule import RuleCritic
from humanagain.models import CriticResult, Finding
from humanagain.profile import load_profile
from humanagain.providers import ProviderError
from humanagain.rewriter import Rewriter
from humanagain.splitter import split_paragraph
from tests.factories import write_profile
from tests.fakes import FakeProvider

GOOD = "짧다. 이 문장은 길고 자연스럽게 이어지며 다시 길어진다. 끝."


def _setup(tmp_path):
    write_profile(tmp_path, rules_yaml="""
banned:
  - pattern: "또한"
    hint: "삭제"
    severity: hard
    max_count: 0
thresholds:
  sentence_len_stdev_min: 0.5
""")
    profile = load_profile(tmp_path)
    return profile, RuleCritic(profile)


def _controller(profile, critic, provider, **cfg):
    return Controller(rewriter=Rewriter(provider, model="m"), rule_critic=critic, profile=profile, config=RewriteConfig(**cfg))


def test_skips_when_baseline_passes(tmp_path):
    profile, critic = _setup(tmp_path)
    prov = FakeProvider([])
    out = _controller(profile, critic, prov).process_paragraph(0, split_paragraph("짧다. 이 문장은 길고 자연스럽게 이어지며 2024년을 말한다. 끝."))
    assert out.rounds == 0 and out.passed and not out.rolled_back and prov.requests == []


def test_picks_best_candidate_and_passes(tmp_path):
    profile, critic = _setup(tmp_path)
    prov = FakeProvider([[GOOD, "또한 매우 좋다."]])
    out = _controller(profile, critic, prov, candidates=2).process_paragraph(0, split_paragraph("또한 초안이다."))
    assert out.final == GOOD and out.passed and out.rounds == 1 and not out.rolled_back
    assert "또한" in prov.requests[0].messages[1]["content"]      # 피드백에 금지 구문 반영


def test_unfaithful_candidate_rejected_and_rolled_back(tmp_path):
    profile, critic = _setup(tmp_path)
    prov = FakeProvider([["매출이 크게 늘었다."]])
    out = _controller(profile, critic, prov).process_paragraph(0, split_paragraph("또한 매출은 42% 증가했다."))
    assert out.rolled_back and out.final == "또한 매출은 42% 증가했다." and not out.passed


def test_improves_over_rounds_until_max_rounds(tmp_path):
    profile, critic = _setup(tmp_path)
    baseline = "또한 매우 정말 사실 기본적으로 어찌 보면 초안이다."
    round1 = "짧다. 이 문장은 길고 자연스럽게 이어지며 다시 길어진다. 끝. 또한 남음."
    round2 = GOOD
    prov = FakeProvider([[round1], [round2]])
    out = _controller(profile, critic, prov, max_rounds=2).process_paragraph(0, split_paragraph(baseline))
    assert out.rounds == 2 and out.final == round2 and out.passed


def test_identical_candidate_stops_without_looping(tmp_path):
    profile, critic = _setup(tmp_path)
    prov = FakeProvider([["또한 초안이다."], ["또한 초안이다."]])
    out = _controller(profile, critic, prov, max_rounds=3).process_paragraph(0, split_paragraph("또한 초안이다."))
    assert out.rounds == 1 and out.rolled_back and len(prov.requests) == 1


def test_provider_error_rolls_back_instead_of_raising(tmp_path):
    profile, critic = _setup(tmp_path)

    class Boom:
        def complete(self, request):
            raise ProviderError("down")

    out = _controller(profile, critic, Boom()).process_paragraph(0, split_paragraph("또한 초안이다."))
    assert out.rolled_back and out.final == "또한 초안이다." and not out.passed


def test_trim_only_mode_and_faithfulness(tmp_path):
    profile, critic = _setup(tmp_path)
    prov = FakeProvider([["숫자가 빠진 문단"]])
    out = _controller(profile, critic, prov, mode="trim-only").process_paragraph(0, split_paragraph("숫자 42가 있는 문단."))
    assert out.rolled_back and out.final == "숫자 42가 있는 문단." and out.rounds == 1
    prov2 = FakeProvider([["숫자 42가 있는 문단."]])
    out2 = _controller(profile, critic, prov2, mode="trim-only").process_paragraph(0, split_paragraph("숫자 42가 있는 문단."))
    assert not out2.rolled_back and out2.rounds == 1


def test_extra_feedback_triggers_rewrite_even_when_baseline_passes(tmp_path):
    profile, critic = _setup(tmp_path)
    alt = "우리는 천천히 걸었다. 그러다 오래된 골목에서 멈춰 서서 한참을 바라보았다."
    prov = FakeProvider([[alt]])
    out = _controller(profile, critic, prov).process_paragraph(
        0, split_paragraph(GOOD),
        extra_feedback=("문단 시작 표현이 반복됩니다: '짧다'",),
    )
    assert out.final == alt and out.passed and out.rounds == 1 and not out.rolled_back
    assert "문단 시작 표현이 반복됩니다" in prov.requests[0].messages[1]["content"]


def test_heading_and_list_structure_are_enforced(tmp_path):
    profile, critic = _setup(tmp_path)
    prov = FakeProvider([["제목"]])
    out = _controller(profile, critic, prov).process_paragraph(
        0, split_paragraph("# 또한 제목"), block_kind="heading",
    )
    assert out.rolled_back and out.final == "# 또한 제목"

    prov2 = FakeProvider([["- 하나\n- 둘"]])
    out2 = _controller(profile, critic, prov2).process_paragraph(
        0, split_paragraph("- 또한 하나\n- 둘"), block_kind="list",
    )
    assert not out2.rolled_back and out2.final == "- 하나\n- 둘" and out2.passed


def test_prefers_hard_clean_candidate_over_higher_scoring_hard_candidate(tmp_path):
    profile, critic = _setup(tmp_path)
    baseline = "또한 매우 정말 사실 기본적으로 어찌 보면 초안이다."
    hard_only = "짧다. 이 문장은 길고 자연스럽게 이어지며 다시 길어진다. 또한 끝."
    soft_only = "매우 정말 사실 짧다. 하나 둘 셋 넷."
    prov = FakeProvider([[hard_only, soft_only]])
    out = _controller(profile, critic, prov, candidates=2).process_paragraph(0, split_paragraph(baseline))
    assert out.final == soft_only
    assert not any(f.severity == "hard" for f in out.remaining_findings)


def test_feedback_and_combined_score_helpers():
    r = CriticResult(critic="rule", target="p", severity="soft", passed=False, score=0.5, findings=[
        Finding(type="a", message="m1", severity="hard", hint="h1"),
        Finding(type="b", message="m2", severity="soft"),
        Finding(type="c", message="m3", severity="info"),
    ])
    assert feedback_from(r, limit=1) == ["m1 (h1)"]
    assert feedback_from(r, limit=0) == []
    assert feedback_from(r) == ["m1 (h1)", "m2"]
    lr = CriticResult(critic="learned", target="p", severity="info", passed=True, score=1.0)
    assert combined_score(r, lr, 0.9) == pytest.approx(0.75)
    assert combined_score(r, None, 0.25) == 0.5
