from humanagain.critic.rule import RuleCritic
from humanagain.profile import load_profile
from humanagain.splitter import split_paragraph
from tests.factories import write_profile


def _critic(tmp_path, rules_yaml="", style=None):
    write_profile(tmp_path, rules_yaml=rules_yaml, style=style)
    return RuleCritic(load_profile(tmp_path))


def test_banned_phrase_finding_with_span(tmp_path):
    c = _critic(tmp_path)
    r = c.evaluate(split_paragraph("결론적으로 이 글은 좋다."))
    assert not r.passed and r.severity == "hard"
    f = [f for f in r.findings if f.type == "banned_phrase"][0]
    assert f.text == "결론적으로" and f.span is not None
    assert f.hint and f.expected == (None, 0.0)


def test_uniform_sentences_fail_rhythm_and_clean_passes(tmp_path):
    c = _critic(tmp_path, "thresholds:\n  sentence_len_stdev_min: 1.0\n")
    uniform = split_paragraph("하나 둘 셋 넷. 하나 둘 셋 넷. 하나 둘 셋 넷.")
    r = c.evaluate(uniform)
    assert not r.passed
    assert any(f.type == "sentence_len_stdev" for f in r.findings)
    clean = c.evaluate(split_paragraph("짧다. 이 문장은 조금 더 길고 자연스럽게 이어지며 2024년을 언급한다. 끝."))
    assert clean.passed and clean.score == 1.0
    assert not any(f.severity != "info" for f in clean.findings)


def test_list_symmetry_flagged_only_for_list_kind(tmp_path):
    c = _critic(tmp_path)
    text = "- 알파가나\n- 베타다라\n- 감마마바"
    r_list = c.evaluate(split_paragraph(text), block_kind="list")
    assert any(f.type == "bullet_symmetry" for f in r_list.findings)
    r_para = c.evaluate(split_paragraph(text), block_kind="paragraph")
    assert not any(f.type == "bullet_symmetry" for f in r_para.findings)


def test_style_baseline_used_when_threshold_none(tmp_path):
    c = _critic(tmp_path, style={"sentence_len_stdev": {"p10": 3.0}})
    r = c.evaluate(split_paragraph("하나 둘 셋. 하나 둘 셋. 하나 둘 셋."))
    f = [f for f in r.findings if f.type == "sentence_len_stdev"][0]
    assert f.expected == (3.0, None)


def test_em_dash_is_rejected_by_default(tmp_path):
    c = _critic(tmp_path)
    r = c.evaluate(split_paragraph("이것은 테스트다 — 하지만 대시가 들어 있다. 그리고 문장은 조금 더 길어진다."))
    assert not r.passed
    assert any(f.type == "em_dash" for f in r.findings)


def test_middle_dot_and_short_sentence_run_findings(tmp_path):
    c = _critic(tmp_path)
    r = c.evaluate(split_paragraph("사과·배·포도는 맛있다. 그리고 문장은 조금 더 길어진다."))
    assert any(f.type == "middle_dot" for f in r.findings)
    r2 = c.evaluate(split_paragraph("좋다. 빠르다. 쉽다. 좋다. 이 문장은 길고 자연스럽게 이어진다."))
    assert any(f.type == "short_sentence_run" for f in r2.findings)
    r3 = c.evaluate(split_paragraph("좋다. 빠르다. 쉽다. 이 문장은 길고 자연스럽게 이어지며 다시 길어진다."))
    assert not any(f.type == "short_sentence_run" for f in r3.findings)


def test_english_register_thresholds(tmp_path):
    write_profile(tmp_path, language="en", rules_yaml="""
thresholds:
  contraction_ratio_min: 0.1
  passive_ratio_max: 0.05
  sentence_len_stdev_min: 0.5
""")
    c = RuleCritic(load_profile(tmp_path))
    no_contractions = c.evaluate(split_paragraph("This is good. It is nice and the day is bright."))
    assert any(f.type == "contraction_ratio" for f in no_contractions.findings)
    passive = c.evaluate(split_paragraph("The code was written quickly. The result was reviewed by the team. It's fine."))
    assert any(f.type == "passive_ratio" for f in passive.findings)


def test_ending_mix_and_specificity_info(tmp_path):
    c = _critic(tmp_path)
    text = "이것은 좋습니다. 저것은 좋아요. 그것도 좋아요. 모두 좋습니다."
    r = c.evaluate(split_paragraph(text))
    assert any(f.type == "ending_mix" for f in r.findings)
    info = [f for f in r.findings if f.type == "no_concrete_detail"]
    assert info and info[0].severity == "info"
