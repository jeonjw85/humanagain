from humanagain.metrics import compute_metrics, split_list_items
from humanagain.profile import load_base_rules
from humanagain.splitter import split_paragraph
from humanagain.textutil import similarity


def test_sentence_length_stats_and_ratios():
    rules = load_base_rules("ko")
    p = split_paragraph("매우 좋다. 사실 정말 좋다. 이 문장은 조금 더 길게 쓰여졌다.")
    m = compute_metrics(p, "ko", rules)
    assert m.sentence_count == 3
    assert m.filler_ratio > 0
    assert m.sentence_len_stdev > 0
    assert m.opener_diversity > 0


def test_short_paragraph_and_empty_sentences_do_not_divide():
    rules = load_base_rules("ko")
    m = compute_metrics(split_paragraph("한 문장"), "ko", rules)
    assert m.sentence_count == 1 and m.sentence_len_stdev == 0.0
    m2 = compute_metrics(split_paragraph(""), "ko", rules)
    assert m2.sentence_count == 0 and m2.opener_diversity == 0.0


def test_bullet_symmetry_only_for_lists():
    rules = load_base_rules("ko")
    text = "- 알파가나\n- 베타다라\n- 감마마바"
    assert len(split_list_items(text)) == 3
    m = compute_metrics(split_paragraph(text), "ko", rules, block_kind="list")
    assert m.bullet_symmetry_cv is not None and m.bullet_symmetry_cv < 0.25
    m2 = compute_metrics(split_paragraph(text), "ko", rules, block_kind="paragraph")
    assert m2.bullet_symmetry_cv is None


def test_tricolon_and_similarity():
    rules = load_base_rules("ko")
    m = compute_metrics(split_paragraph("사과, 배, 포도는 맛있다."), "ko", rules)
    assert m.tricolon_count == 1
    assert similarity("가 나 다", "가 나 다") == 1.0
    assert similarity("", "") == 1.0
    assert similarity("가 나 다", "완전 다른 말") < 0.5


def test_middle_dot_and_short_sentence_run_metrics():
    rules = load_base_rules("ko")
    m = compute_metrics(split_paragraph("사과·배·포도는 맛있다."), "ko", rules)
    assert m.middle_dot_count == 2
    m2 = compute_metrics(split_paragraph("좋다. 빠르다. 쉽다. 좋다. 이 문장은 길고 자연스럽게 이어진다."), "ko", rules)
    assert m2.short_sentence_run == 4


def test_english_register_metrics():
    rules = load_base_rules("en")
    m = compute_metrics(split_paragraph("It's good, isn't it? The code was written quickly."), "en", rules)
    assert m.contraction_count == 2 and m.contraction_ratio > 0
    assert m.passive_count == 1 and m.passive_ratio > 0
