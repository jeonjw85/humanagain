from humanagain.report import ParagraphReport, Report, render_report_markdown, report_to_dict, word_diff


def test_word_diff_ops():
    ops = word_diff("a b c", "a x c")
    assert [o.op for o in ops] == ["equal", "replace", "equal"]
    assert ops[1].original == "b" and ops[1].revised == "x"
    assert [o.op for o in word_diff("a", "a b")] == ["equal", "insert"]
    assert [o.op for o in word_diff("a b", "a")] == ["equal", "delete"]


def test_report_dict_and_markdown():
    pr = ParagraphReport(block_index=0, kind="paragraph", original="또한 초안.", final="초안입니다.", rounds=1,
                         passed=True, score=1.0, rolled_back=False, remaining_findings=[], trim_edits=[])
    rep = Report(profile="ko-blog", language="ko", mode="rewrite", config={}, original="또한 초안.", final="초안입니다.",
                 paragraphs=[pr], trim_edits=[], specificity_warnings=["block 0: 구체성 없음"], meta={"model": "m", "rounds_total": 1})
    d = report_to_dict(rep)
    assert d["profile"] == "ko-blog" and d["paragraphs"][0]["final"] == "초안입니다."
    md = render_report_markdown(rep)
    for token in ("ko-blog", "통과 1/1", "롤백 0", "남은 이슈", "trim 로그", "specificity", "- 또한", "+ 초안입니다."):
        assert token in md
