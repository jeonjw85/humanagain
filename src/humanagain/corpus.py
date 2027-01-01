import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

from humanagain.profile import Profile

EVAL_PERCENT = 15


class CorpusError(ValueError):
    pass


@dataclass(frozen=True)
class CorpusDoc:
    doc_id: str
    text: str
    language: str
    license: str
    year: int
    source_path: str
    split: Literal["train", "eval"]


def split_for(doc_id: str) -> Literal["train", "eval"]:
    bucket = int(hashlib.sha1(doc_id.encode()).hexdigest(), 16) % 100
    return "eval" if bucket < EVAL_PERCENT else "train"


def _split_frontmatter(text: str) -> tuple[dict, str]:
    lines = text.splitlines(keepends=True)
    if lines and lines[0].strip() == "---":
        for idx in range(1, len(lines)):
            if lines[idx].strip() == "---":
                try:
                    meta = yaml.safe_load("".join(lines[1:idx])) or {}
                except yaml.YAMLError:
                    meta = {}
                if not isinstance(meta, dict):
                    meta = {}
                return meta, "".join(lines[idx + 1:])
    return {}, text


def load_corpus(profile: Profile) -> list[CorpusDoc]:
    docs: list[CorpusDoc] = []
    for source in profile.sources:
        files = sorted(profile.root.glob(source.path))
        for path in files:
            if not path.is_file() or path.suffix.lower() not in (".md", ".txt"):
                continue
            text = path.read_text(encoding="utf-8")
            meta, body = _split_frontmatter(text)
            try:
                year = int(meta.get("year", source.years[1]))
            except (TypeError, ValueError):
                year = source.years[1]
            if year > profile.cutoff.year:
                continue
            doc_id = path.relative_to(profile.root).with_suffix("").as_posix()
            docs.append(CorpusDoc(
                doc_id=doc_id,
                text=body,
                language=profile.language,
                license=source.license,
                year=year,
                source_path=source.path,
                split=split_for(doc_id),
            ))
    if not docs:
        raise CorpusError(f"no corpus documents found for profile {profile.name!r}")
    return docs
