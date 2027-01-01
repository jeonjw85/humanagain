import json
from pathlib import Path
from typing import Sequence

from humanagain.evaluator import EvalSample
from humanagain.models import PROSE_KINDS


def collect_hard_negatives(
    samples: Sequence[EvalSample],
    pipeline,
    *,
    min_chars: int = 40,
) -> list[str]:
    texts: list[str] = []
    seen: set[str] = set()
    for sample in samples:
        report = pipeline.rewrite_text(sample.ai_draft)
        for p in report.paragraphs:
            if p.kind not in PROSE_KINDS:
                continue
            text = p.final.strip()
            if len(text) < min_chars or text in seen:
                continue
            seen.add(text)
            texts.append(text)
    return texts


def write_hard_negatives(path: Path, texts: Sequence[str]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for text in texts:
            fh.write(json.dumps({"text": text}, ensure_ascii=False) + "\n")


def load_hard_negatives(path: Path) -> list[str]:
    path = Path(path)
    if not path.exists():
        return []
    out: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if isinstance(row, dict) and isinstance(row.get("text"), str):
            out.append(row["text"])
    return out
