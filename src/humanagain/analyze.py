import json
import math
import statistics
from collections import Counter
from pathlib import Path
from typing import Any, Sequence

from humanagain.corpus import CorpusDoc, load_corpus
from humanagain.embeddings import EmbeddingProvider, HashingEmbedding
from humanagain.metrics import compute_metrics
from humanagain.models import Paragraph
from humanagain.profile import Profile, RulePack, StyleStats, load_profile
from humanagain.retriever import build_exemplars, write_exemplars
from humanagain.splitter import split_document


def _percentile(sorted_vals: Sequence[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = q / 100.0 * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    return float(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo))


def _dist(values: Sequence[float], keys: Sequence[str]) -> dict[str, float]:
    if not values:
        return {k: 0.0 for k in keys}
    ordered = sorted(float(v) for v in values)
    out: dict[str, float] = {}
    for k in keys:
        if k == "mean":
            out[k] = float(statistics.fmean(ordered))
        elif k == "stdev":
            out[k] = float(statistics.pstdev(ordered))
        elif k.startswith("p") and k[1:].isdigit():
            out[k] = _percentile(ordered, float(k[1:]))
    return out


def compute_style(docs: Sequence[CorpusDoc], language: str, rules: RulePack) -> StyleStats:
    train = [d for d in docs if d.split == "train"]
    paragraphs: list[Paragraph] = []
    list_block_count = 0
    for doc in train:
        for block in split_document(doc.text).blocks:
            if block.kind == "paragraph" and block.paragraph is not None:
                paragraphs.append(block.paragraph)
            elif block.kind == "list":
                list_block_count += 1

    per_para = [compute_metrics(p, language, rules, block_kind="paragraph") for p in paragraphs]
    sentence_lengths = [len(s.text.split()) for p in paragraphs for s in p.sentences]
    char_total = sum(m.char_count for m in per_para)

    ending_counter: Counter[str] = Counter()
    for m in per_para:
        for ending, count in m.ending_styles.items():
            ending_counter[ending] += count
    ending_total = sum(ending_counter.values())
    ending_styles = (
        {e: c / ending_total for e, c in ending_counter.most_common()} if ending_total else {}
    )

    bigrams: Counter[str] = Counter()
    for p in paragraphs:
        tokens = p.text.split()
        for a, b in zip(tokens, tokens[1:]):
            bigrams[f"{a} {b}"] += 1
    top_bigrams = [bg for bg, _ in bigrams.most_common(10)]

    data: dict[str, Any] = {
        "language": language,
        "doc_count": len(train),
        "paragraph_count": len(paragraphs),
        "sentence_count": len(sentence_lengths),
        "sentence_words": _dist(sentence_lengths, ("mean", "stdev", "p10", "p50", "p90")),
        "sentence_len_stdev": _dist([m.sentence_len_stdev for m in per_para], ("mean", "p10", "p90")),
        "filler_ratio": _dist([m.filler_ratio for m in per_para], ("mean", "p90")),
        "hedge_ratio": _dist([m.hedge_ratio for m in per_para], ("mean", "p90")),
        "opener_diversity": _dist([m.opener_diversity for m in per_para], ("mean", "p10")),
        "contraction_ratio": _dist([m.contraction_ratio for m in per_para], ("mean", "p10", "p90")),
        "passive_ratio": _dist([m.passive_ratio for m in per_para], ("mean", "p90")),
        "punctuation_per_1000_chars": {
            "em_dash": (sum(m.em_dash_count for m in per_para) / char_total * 1000.0) if char_total else 0.0,
            "ellipsis": (sum(m.ellipsis_count for m in per_para) / char_total * 1000.0) if char_total else 0.0,
        },
        "bullet_ratio": (list_block_count / max(1, list_block_count + len(paragraphs))),
        "ending_styles": ending_styles,
        "top_bigrams": top_bigrams,
    }
    return StyleStats.from_dict(data)


def analyze_profile(profile_dir: Path, embedder: EmbeddingProvider | None = None) -> Profile:
    root = Path(profile_dir)
    profile = load_profile(root)
    docs = load_corpus(profile)
    style = compute_style(docs, profile.language, profile.rules)
    style_path = root / "style.json"
    style_path.write_text(
        json.dumps(style.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    embedder = embedder if embedder is not None else HashingEmbedding()
    write_exemplars(root / "exemplars.idx", build_exemplars(docs, embedder), embedder)
    return load_profile(root)
