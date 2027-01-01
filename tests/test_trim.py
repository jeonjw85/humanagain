from humanagain.profile import load_base_rules
from humanagain.splitter import extract_protected
from humanagain.trim import apply_rule_trim


def test_aggression_levels():
    rules = load_base_rules("ko").trim
    text = "매우 좋다. 또한 빠르다."
    out_low, edits_low = apply_rule_trim(text, rules, "low")
    assert out_low == "좋다. 또한 빠르다."
    assert [e.matched for e in edits_low] == ["매우 "]
    out_high, edits_high = apply_rule_trim(text, rules, "high")
    assert out_high == "좋다. 빠르다."
    assert {e.matched for e in edits_high} == {"매우 ", "또한 "}
    assert all(e.reason for e in edits_high)


def test_protected_spans_untouched():
    text = '그는 "매우 좋다"고 말했다. 매우 좋다.'
    protected = extract_protected(text)
    out, edits = apply_rule_trim(text, load_base_rules("ko").trim, "low", protected)
    assert out == '그는 "매우 좋다"고 말했다. 좋다.'
    assert len(edits) == 1 and edits[0].matched == "매우 "


def test_english_base_trim():
    rules = load_base_rules("en").trim
    out, edits = apply_rule_trim("In order to win, it is very good.", rules, "medium")
    assert out == "To win, it is good."
    assert len(edits) == 2


def test_no_change_returns_empty_edits():
    out, edits = apply_rule_trim("그냥 문장이다.", load_base_rules("ko").trim, "high")
    assert out == "그냥 문장이다." and edits == []


def test_english_trim_respects_real_protected_spans():
    text = "In order to win, it is very good."
    out, edits = apply_rule_trim(text, load_base_rules("en").trim, "medium", extract_protected(text))
    assert out == "To win, it is good." and len(edits) == 2
