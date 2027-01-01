from humanagain.splitter import detect_language, render_document, split_document, split_paragraph


def test_detect_language():
    assert detect_language("안녕하세요. 오늘 날씨가 좋네요.") == "ko"
    assert detect_language("Hello there. Nice day.") == "en"
    assert detect_language("12345 ----") == "en"          # 글자 없음 → en, 예외 없음
    assert detect_language("한글 mixed English text 입니다") == "ko"


def test_split_document_block_kinds_and_non_prose():
    text = "\n\n".join([
        "---\ntitle: x\n---",
        "# 제목",
        "첫 문장입니다. 둘째 문장입니다.",
        "```python\nprint(\"매우\")\n```",
        "| a | b |\n|---|---|\n| 1 | 2 |",
        "> 인용문입니다.",
        "- 항목 하나\n- 항목 둘",
    ])
    doc = split_document(text)
    assert [b.kind for b in doc.blocks] == ["frontmatter", "heading", "paragraph", "code", "table", "quote", "list"]
    para = doc.blocks[2]
    assert [s.text for s in para.paragraph.sentences] == ["첫 문장입니다.", "둘째 문장입니다."]
    assert render_document(doc) == text
    assert doc.blocks[3].paragraph is None and doc.blocks[5].paragraph is None


def test_protected_spans_and_offsets():
    text = "2024년 3월 15일에 Kim Min-su가 \"정말 좋다\"고 3명에게 말했다. 참고 https://example.com"
    para = split_paragraph(text)
    kinds = {p.kind for p in para.protected}
    assert {"date", "number", "entity", "quote", "url"} <= kinds
    for s in para.sentences:
        assert text[s.span.start:s.span.end] == s.text
    assert len(para.sentences) == 2


def test_single_sentence_and_empty():
    p = split_paragraph("한 문장만 있다")
    assert len(p.sentences) == 1 and p.sentences[0].text == "한 문장만 있다"
    assert render_document(split_document("")) == ""


def test_sentence_initial_capitalized_words_not_entities():
    p = split_paragraph("This is very good. It is nice.")
    assert not [x for x in p.protected if x.kind == "entity"]
    assert any(x.kind == "entity" for x in split_paragraph("I visited Starbucks yesterday.").protected)


def test_contractions_are_not_quotes():
    p = split_paragraph("It's not good, it's bad.")
    assert not [x for x in p.protected if x.kind == "quote"]
    assert any(x.kind == "quote" for x in split_paragraph("He said 'hello there' quietly.").protected)
