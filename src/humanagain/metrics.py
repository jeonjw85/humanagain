import re
import statistics
from dataclasses import dataclass
from typing import Sequence

from humanagain.models import BlockKind, Paragraph
from humanagain.profile import RulePack

_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+(.*)$")
_EM_DASH_RE = re.compile(r"[—–]")
_ELLIPSIS_RE = re.compile(r"…|\.\.\.")
_TRICOLON_RE = re.compile(
    r"[가-힣A-Za-z]+,\s*[가-힣A-Za-z]+,\s*(?:and\s+|그리고\s+)?[가-힣A-Za-z]+"
)
_CONTRACTION_RE = re.compile(r"\b\w+['’](?:s|t|re|ve|ll|d|m)\b", re.I)
_PASSIVE_RE = re.compile(
    r"\b(?:is|are|was|were|be|been|being)\s+(?:\w+ed|written|made|done|given|taken|seen|known|shown|built|sent|kept|found|held|left)\b",
    re.I,
)
SHORT_SENTENCE_WORDS = 4


@dataclass(frozen=True)
class ParagraphMetrics:
    sentence_count: int
    word_count: int
    char_count: int
    sentence_len_mean: float
    sentence_len_stdev: float
    filler_ratio: float
    hedge_ratio: float
    em_dash_count: int
    ellipsis_count: int
    opener_diversity: float
    tricolon_count: int
    bullet_symmetry_cv: float | None
    connector_counts: dict[str, int]
    ending_styles: dict[str, int]
    middle_dot_count: int = 0
    short_sentence_run: int = 0
    contraction_count: int = 0
    contraction_ratio: float = 0.0
    passive_count: int = 0
    passive_ratio: float = 0.0


def count_matches(patterns: Sequence[str], text: str) -> int:
    return sum(len(re.findall(p, text)) for p in patterns)


def split_list_items(text: str) -> list[str]:
    items: list[str] = []
    for line in text.splitlines():
        m = _LIST_ITEM_RE.match(line)
        if m:
            items.append(m.group(1).strip())
    return items


def _opener(sentence_text: str) -> str:
    tokens = sentence_text.split()
    if not tokens:
        return ""
    return tokens[0].lower().strip(".,!?…\"'()[]{}")


def compute_metrics(
    paragraph: Paragraph,
    language: str,
    rules: RulePack,
    *,
    block_kind: BlockKind = "paragraph",
) -> ParagraphMetrics:
    text = paragraph.text
    sentences = paragraph.sentences
    sentence_count = len(sentences)
    words = text.split()
    word_count = len(words)
    lengths = [len(s.text.split()) for s in sentences]
    mean_len = statistics.fmean(lengths) if lengths else 0.0
    stdev_len = statistics.pstdev(lengths) if lengths else 0.0

    filler_ratio = count_matches(rules.fillers, text) / max(1, word_count)
    hedge_ratio = count_matches(rules.hedges, text) / max(1, word_count)
    em_dash_count = len(_EM_DASH_RE.findall(text))
    ellipsis_count = len(_ELLIPSIS_RE.findall(text))
    openers = {_opener(s.text) for s in sentences if s.text.split()}
    opener_diversity = (len(openers) / sentence_count) if sentence_count else 0.0
    tricolon_count = len(_TRICOLON_RE.findall(text))

    bullet_symmetry_cv: float | None = None
    if block_kind == "list":
        items = split_list_items(text)
        if len(items) >= 3:
            item_lengths = [len(i) for i in items]
            mean = statistics.fmean(item_lengths)
            bullet_symmetry_cv = 0.0 if mean == 0 else statistics.pstdev(item_lengths) / mean

    connector_counts = {p: len(re.findall(p, text)) for p in rules.connectors}

    ending_styles: dict[str, int] = {}
    if language == "ko":
        for s in sentences:
            stripped = s.text.rstrip(".!?… ").strip()
            for ending in rules.endings:
                if stripped.endswith(ending):
                    ending_styles[ending] = ending_styles.get(ending, 0) + 1
                    break

    middle_dot_count = text.count("·")
    short_sentence_run = 0
    current_run = 0
    for n in lengths:
        if n <= SHORT_SENTENCE_WORDS:
            current_run += 1
            short_sentence_run = max(short_sentence_run, current_run)
        else:
            current_run = 0

    contraction_count = len(_CONTRACTION_RE.findall(text))
    passive_count = len(_PASSIVE_RE.findall(text))
    contraction_ratio = contraction_count / max(1, word_count)
    passive_ratio = passive_count / max(1, sentence_count)

    return ParagraphMetrics(
        sentence_count=sentence_count,
        word_count=word_count,
        char_count=len(text),
        sentence_len_mean=mean_len,
        sentence_len_stdev=stdev_len,
        filler_ratio=filler_ratio,
        hedge_ratio=hedge_ratio,
        em_dash_count=em_dash_count,
        ellipsis_count=ellipsis_count,
        opener_diversity=opener_diversity,
        tricolon_count=tricolon_count,
        bullet_symmetry_cv=bullet_symmetry_cv,
        connector_counts=connector_counts,
        ending_styles=ending_styles,
        middle_dot_count=middle_dot_count,
        short_sentence_run=short_sentence_run,
        contraction_count=contraction_count,
        contraction_ratio=contraction_ratio,
        passive_count=passive_count,
        passive_ratio=passive_ratio,
    )
