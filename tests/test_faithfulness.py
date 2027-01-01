from humanagain.critic.faithfulness import FaithfulnessJudge, check_faithfulness
from humanagain.splitter import split_paragraph
from tests.fakes import FakeProvider


def test_preserves_details_passes():
    orig = split_paragraph('2024년 3월 15일에 "좋다"고 말했다. 참고 https://example.com')
    rev = '2024년 3월 15일, 그는 "좋다"고 했다. 자세한 것은 https://example.com 참고.'
    r = check_faithfulness(orig, rev)
    assert r.passed and r.findings == ()


def test_missing_number_and_added_detail_fail():
    orig = split_paragraph("매출은 42% 증가했다.")
    r = check_faithfulness(orig, "매출이 크게 늘었다.")
    assert not r.passed and any(f.type == "missing_protected" and f.text == "42%" for f in r.findings)
    r2 = check_faithfulness(orig, "2023년 매출은 42% 증가했다.")
    assert not r2.passed and any(f.type == "added_detail" for f in r2.findings)


def test_negation_drift_fails_ko_and_en():
    r = check_faithfulness(split_paragraph("중요하지 않다."), "중요하다.")
    assert any(f.type == "negation_drift" for f in r.findings)
    r2 = check_faithfulness(split_paragraph("It is not good."), "It is good.")
    assert any(f.type == "negation_drift" for f in r2.findings)


def test_additive_not_just_is_not_a_negation_cue():
    orig = split_paragraph("It is not just a hobby, but a way to reflect.")
    rev = "It is more than a hobby; it is a way to reflect."
    assert check_faithfulness(orig, rev).passed
    orig2 = split_paragraph("It is not only fast but also cheap.")
    assert check_faithfulness(orig2, "It is fast and cheap.").passed


def test_empty_revision_fails():
    r = check_faithfulness(split_paragraph("숫자 42가 있다."), "")
    assert not r.passed


def test_faithful_english_rewrite_passes():
    orig = split_paragraph("This is very good. It is nice.")
    assert check_faithfulness(orig, "Good stuff. Nice.").passed


def test_structure_preserved_heading_and_list():
    from humanagain.critic.faithfulness import structure_preserved

    assert not structure_preserved("heading", "# 제목", "제목")
    assert structure_preserved("heading", "# 제목", "## 새 제목")
    assert not structure_preserved("list", "- 하나\n- 둘", "하나\n둘")
    assert not structure_preserved("list", "- 하나\n- 둘", "- 하나")
    assert structure_preserved("list", "- 하나\n- 둘", "- 하나\n- 둘")
    assert structure_preserved("paragraph", "원문", "아무거나")


def test_added_named_entity_fails():
    orig = split_paragraph("그는 어제 산책했다.")
    r = check_faithfulness(orig, "그는 어제 Starbucks에 갔다.")
    assert not r.passed and any(f.type == "added_detail" and f.text == "Starbucks" for f in r.findings)


def test_number_units_are_preserved_as_a_span():
    orig = split_paragraph("응답 시간은 100ms 안에 끝났다.")
    assert [p.text for p in orig.protected if p.kind == "number"] == ["100ms"]
    assert check_faithfulness(orig, "응답 시간은 100ms 안에 끝났다.").passed
    bad = check_faithfulness(orig, "응답 시간은 100s 안에 끝났다.")
    assert not bad.passed
    assert any(f.type == "missing_protected" and f.text == "100ms" for f in bad.findings)
    assert any(f.type == "added_detail" and f.text == "100s" for f in bad.findings)


def test_judge_accepts_rejects_and_handles_garbage():
    orig, rev = "원문 문장이다.", "바뀐 문장이다."
    ok = FaithfulnessJudge(FakeProvider(['{"preserved": true, "reason": "ok"}']), model="m")
    assert ok.judge(orig, rev).passed
    bad = FaithfulnessJudge(FakeProvider(['```json\n{"preserved": false, "reason": "의미가 다름"}\n```']), model="m")
    r = bad.judge(orig, rev)
    assert not r.passed and r.findings[0].type == "judge_rejected" and r.findings[0].message == "의미가 다름"
    garbage = FaithfulnessJudge(FakeProvider(["not json"]), model="m")
    r2 = garbage.judge(orig, rev)
    assert not r2.passed and r2.findings[0].type == "judge_error"
