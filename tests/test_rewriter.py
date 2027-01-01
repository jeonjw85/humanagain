from humanagain.profile import load_profile
from humanagain.providers import LLMRequest
from humanagain.retriever import Exemplar
from humanagain.rewriter import HARD_CONSTRAINTS, RewriteRequest, Rewriter, build_rewrite_messages
from humanagain.splitter import split_paragraph
from tests.factories import write_profile
from tests.fakes import FakeProvider


def _profile(tmp_path):
    write_profile(tmp_path, style={"sentence_words": {"mean": 11.5, "stdev": 4.0}}, rules_yaml="""
banned:
  - pattern: "결론적으로"
    hint: "삭제"
    severity: hard
""")
    return load_profile(tmp_path)


def test_build_messages_contains_constraints_examples_feedback(tmp_path):
    p = _profile(tmp_path)
    ex = (Exemplar("d", 0, "실제 예시 문단입니다.", (0.1, 0.2)),)
    req = RewriteRequest(paragraph=split_paragraph("결론적으로 초안 문단이다."), block_kind="paragraph",
                         profile=p, exemplars=ex, feedback=("문장 길이를 더 변화 있게",), candidates=2)
    msgs = build_rewrite_messages(req)
    assert msgs[0]["role"] == "system"
    for c in HARD_CONSTRAINTS:
        assert c in msgs[0]["content"]
    user = msgs[1]["content"]
    for token in ("[프로파일]", "[스타일 기준]", "[금지 구문]", "[실제 예시]", "[원문]", "[수정 지시]",
                  "실제 예시 문단입니다.", "결론적으로 초안 문단이다.", "- 문장 길이를 더 변화 있게", "11.5", "결론적으로: 삭제"):
        assert token in user
    assert "목록 항목의 길이를" not in user


def test_build_messages_without_style_or_exemplars(tmp_path):
    write_profile(tmp_path)
    p = load_profile(tmp_path)
    req = RewriteRequest(paragraph=split_paragraph("- 항목 하나"), block_kind="list", profile=p)
    user = build_rewrite_messages(req)[1]["content"]
    assert "스타일 통계 없음" in user and "없음" in user
    assert "목록 항목의 길이를 인위적으로 고르게 맞추지 마라." in user


def test_rewrite_returns_stripped_nonempty_candidates(tmp_path):
    p = _profile(tmp_path)
    prov = FakeProvider([["  결과 A  ", "", "결과 B"]])
    rw = Rewriter(prov, model="m1", temperature=0.2)
    req = RewriteRequest(paragraph=split_paragraph("원문"), block_kind="paragraph", profile=p, candidates=3)
    assert rw.rewrite(req) == ["결과 A", "결과 B"]
    sent: LLMRequest = prov.requests[0]
    assert sent.model == "m1" and sent.temperature == 0.2 and sent.n == 3


def test_trim_only_prompt_is_delete_only(tmp_path):
    p = _profile(tmp_path)
    prov = FakeProvider([["  다듬은 문단  "]])
    rw = Rewriter(prov, model="m1")
    assert rw.trim_only(split_paragraph("매우 좋은 문단"), p) == "다듬은 문단"
    sent = prov.requests[0]
    assert sent.n == 1
    assert "삭제만 허용" in sent.messages[0]["content"]


def test_build_messages_includes_profile_endings(tmp_path):
    write_profile(tmp_path, rules_yaml='endings: ["음", "함"]\n')
    p = load_profile(tmp_path)
    req = RewriteRequest(paragraph=split_paragraph("테스트 문장"), block_kind="paragraph", profile=p)
    assert "endings: 음, 함" in build_rewrite_messages(req)[1]["content"]


def test_rewrite_falls_back_to_sequential_calls_when_n_gt_1_unsupported(tmp_path):
    from humanagain.providers import ProviderError

    p = _profile(tmp_path)

    class N1OnlyProvider:
        def __init__(self):
            self.requests = []

        def complete(self, request):
            self.requests.append(request)
            if request.n != 1:
                raise ProviderError("n must be 1")
            return [f"결과 {len(self.requests)}"]

    prov = N1OnlyProvider()
    rw = Rewriter(prov, model="m1")
    req = RewriteRequest(paragraph=split_paragraph("원문"), block_kind="paragraph", profile=p, candidates=3)
    out = rw.rewrite(req)
    assert out == ["결과 2", "결과 3", "결과 4"]
    assert [r.n for r in prov.requests] == [3, 1, 1, 1]
