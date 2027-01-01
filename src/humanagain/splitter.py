import re
from typing import Literal

from humanagain.models import Block, Document, Paragraph, ProtectedSpan, Sentence, Span, PROSE_KINDS

_KO_RE = re.compile(r"[가-힣]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+")
_HEADING_RE = re.compile(r"^#{1,6}\s")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_TABLE_RE = re.compile(r"\|")
_SENT_END_RE = re.compile(r"[.!?…]+(?=\s|$)")

_UNIT = r"(?:%|ms|sec|s|초|분|시간|개|명|원|KB|MB|GB|TB|px|회|배|km|cm|mm|kg|g|MHz|GHz|Hz)"
_PROTECTED_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("url", re.compile(r"https?://\S+")),
    ("quote", re.compile(r'"[^"\n]+"|“[^”\n]+”|(?<!\w)\'[^\'\n]+\'(?!\w)|‘[^’\n]+’')),
    ("date", re.compile(r"\d{4}[-./년]\s?\d{1,2}(?:[-./월]\s?\d{1,2}일?)?")),
    ("number", re.compile(r"\d[\d,\.]*(?:\s?" + _UNIT + r")?(?![A-Za-z])")),
    ("entity", re.compile(r"[A-Z][A-Za-z0-9.\-]+(?:\s+[A-Z][A-Za-z0-9.\-]+)*")),
]


def _at_sentence_start(text: str, pos: int) -> bool:
    j = pos - 1
    while j >= 0 and text[j] in " \t":
        j -= 1
    if j < 0:
        return True
    if text[j] == "\n":
        return True
    return text[j] in ".!?…"


def detect_language(text: str) -> Literal["ko", "en"]:
    ko = len(_KO_RE.findall(text))
    la = len(_LATIN_RE.findall(text))
    if ko == 0:
        return "en"
    return "ko" if ko / max(1, ko + la) >= 0.2 else "en"


def _split_sentences(text: str) -> list[Sentence]:
    sentences: list[Sentence] = []
    start = 0
    for m in _SENT_END_RE.finditer(text):
        end = m.end()
        seg = text[start:end]
        if seg.strip():
            left = start + (len(seg) - len(seg.lstrip()))
            right = end - (len(seg) - len(seg.rstrip()))
            sentences.append(Sentence(text=seg.strip(), span=Span(left, right)))
        start = end
    tail = text[start:]
    if tail.strip():
        left = start + (len(tail) - len(tail.lstrip()))
        right = start + len(tail.rstrip())
        sentences.append(Sentence(text=tail.strip(), span=Span(left, right)))
    return sentences


def extract_protected(text: str) -> list[ProtectedSpan]:
    candidates: list[tuple[int, int, int, str]] = []
    for priority, (kind, rx) in enumerate(_PROTECTED_PATTERNS):
        for m in rx.finditer(text):
            if kind == "entity":
                value = m.group(0)
                if " " not in value and _at_sentence_start(text, m.start()):
                    continue
            candidates.append((priority, m.start(), m.end(), kind))
    candidates.sort(key=lambda c: (c[0], c[1]))
    taken: list[tuple[int, int, str]] = []
    for _, s, e, kind in candidates:
        if any(not (e <= ts or s >= te) for ts, te, _ in taken):
            continue
        taken.append((s, e, kind))
    taken.sort(key=lambda t: t[0])
    return [ProtectedSpan(span=Span(s, e), kind=k, text=text[s:e]) for s, e, k in taken]


def split_paragraph(text: str) -> Paragraph:
    return Paragraph(text=text, sentences=_split_sentences(text), protected=extract_protected(text))


def _starts_block(line: str) -> bool:
    return bool(
        _FENCE_RE.match(line)
        or _HEADING_RE.match(line)
        or line.lstrip().startswith(">")
        or _LIST_RE.match(line)
        or _TABLE_RE.search(line)
    )


def split_document(text: str) -> Document:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    blocks: list[Block] = []
    n = len(lines)
    i = 0
    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if i == 0 and line.strip() == "---":
            j = i + 1
            while j < n and lines[j].strip() != "---":
                j += 1
            if j < n:
                blocks.append(Block("frontmatter", "\n".join(lines[i:j + 1])))
                i = j + 1
                continue
        if _FENCE_RE.match(line):
            fence = _FENCE_RE.match(line).group(1)
            j = i + 1
            while j < n and not lines[j].strip().startswith(fence):
                j += 1
            end = min(j, n - 1)
            blocks.append(Block("code", "\n".join(lines[i:end + 1])))
            i = end + 1
            continue
        if _HEADING_RE.match(line):
            blocks.append(Block("heading", line.rstrip()))
            i += 1
            continue
        if _TABLE_RE.search(line):
            j = i
            while j < n and lines[j].strip() and _TABLE_RE.search(lines[j]):
                j += 1
            blocks.append(Block("table", "\n".join(lines[i:j])))
            i = j
            continue
        if line.lstrip().startswith(">"):
            j = i
            while j < n and lines[j].lstrip().startswith(">"):
                j += 1
            blocks.append(Block("quote", "\n".join(lines[i:j])))
            i = j
            continue
        if _LIST_RE.match(line):
            j = i
            while j < n and _LIST_RE.match(lines[j]):
                j += 1
            blocks.append(Block("list", "\n".join(lines[i:j])))
            i = j
            continue
        j = i + 1
        while j < n and lines[j].strip() and not _starts_block(lines[j]):
            j += 1
        blocks.append(Block("paragraph", "\n".join(lines[i:j])))
        i = j

    lang = detect_language(text)
    for block in blocks:
        if block.kind in PROSE_KINDS:
            block.paragraph = split_paragraph(block.text)
    return Document(language=lang, blocks=blocks)


def render_document(doc: Document) -> str:
    return "\n\n".join(b.text for b in doc.blocks)
