import json
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from humanagain.corpus import CorpusDoc, load_corpus
from humanagain.embeddings import EmbeddingError, EmbeddingProvider, cosine
from humanagain.profile import Profile
from humanagain.splitter import split_document

MIN_EXEMPLAR_CHARS = 80


def _meta_path(path: Path) -> Path:
    return path.with_name(path.stem + ".meta.json")


@dataclass(frozen=True)
class Exemplar:
    doc_id: str
    paragraph_index: int
    text: str
    vector: tuple[float, ...]


class ExemplarIndex:
    def __init__(self, exemplars: Sequence[Exemplar], embedder: EmbeddingProvider):
        self.exemplars = list(exemplars)
        self.embedder = embedder

    def search(self, query: str, k: int = 4) -> list[Exemplar]:
        if not self.exemplars or k <= 0:
            return []
        qvec = self.embedder.embed([query])[0]
        if any(len(ex.vector) != len(qvec) for ex in self.exemplars):
            raise EmbeddingError(
                "exemplar 벡터 차원이 현재 임베딩 차원과 다릅니다. `humanagain analyze`를 다시 실행하세요"
            )
        scored = [(cosine(qvec, ex.vector), pos, ex) for pos, ex in enumerate(self.exemplars)]
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [ex for _, _, ex in scored[:k]]


def extract_exemplars(docs: Sequence[CorpusDoc], language: str) -> list[tuple[str, int, str]]:
    out: list[tuple[str, int, str]] = []
    for doc in docs:
        if doc.split != "train":
            continue
        paragraph_index = 0
        for block in split_document(doc.text).blocks:
            if block.kind != "paragraph":
                continue
            idx = paragraph_index
            paragraph_index += 1
            text = block.text
            if len(text.strip()) >= MIN_EXEMPLAR_CHARS:
                out.append((doc.doc_id, idx, text))
    return out


def build_exemplars(docs: Sequence[CorpusDoc], embedder: EmbeddingProvider) -> list[Exemplar]:
    raw = extract_exemplars(docs, "")
    if not raw:
        return []
    vectors = embedder.embed([text for _, _, text in raw])
    return [
        Exemplar(doc_id=doc_id, paragraph_index=idx, text=text, vector=tuple(vec))
        for (doc_id, idx, text), vec in zip(raw, vectors)
    ]


def write_exemplars(
    path: Path,
    exemplars: Sequence[Exemplar],
    embedder: EmbeddingProvider | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for ex in exemplars:
            row = {
                "doc_id": ex.doc_id,
                "paragraph_index": ex.paragraph_index,
                "text": ex.text,
                "vector": list(ex.vector),
            }
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    if embedder is not None:
        meta = {
            "embedder_class": type(embedder).__name__,
            "dim": len(exemplars[0].vector) if exemplars else getattr(embedder, "dim", None),
        }
        _meta_path(path).write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


def load_exemplars(path: Path) -> list[Exemplar]:
    out: list[Exemplar] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        out.append(Exemplar(
            doc_id=row["doc_id"],
            paragraph_index=int(row["paragraph_index"]),
            text=row["text"],
            vector=tuple(float(v) for v in row["vector"]),
        ))
    return out


def load_or_build_index(profile: Profile, embedder: EmbeddingProvider) -> ExemplarIndex:
    idx_path = profile.root / "exemplars.idx"
    if idx_path.exists():
        meta_path = _meta_path(idx_path)
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                meta = {}
            expected_class = type(embedder).__name__
            if meta.get("embedder_class") and meta["embedder_class"] != expected_class:
                raise EmbeddingError(
                    f"exemplars.idx는 {meta['embedder_class']}로 생성되었고 현재는 {expected_class}입니다. "
                    "`humanagain analyze`를 다시 실행하세요"
                )
            cur_dim = getattr(embedder, "dim", None)
            if meta.get("dim") is not None and cur_dim is not None and int(meta["dim"]) != int(cur_dim):
                raise EmbeddingError(
                    f"exemplars.idx 벡터 차원({meta['dim']})이 현재 임베딩 차원({cur_dim})과 다릅니다. "
                    "`humanagain analyze`를 다시 실행하세요"
                )
        return ExemplarIndex(load_exemplars(idx_path), embedder)
    docs = load_corpus(profile)
    return ExemplarIndex(build_exemplars(docs, embedder), embedder)
