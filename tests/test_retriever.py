import json

from humanagain.analyze import analyze_profile
from humanagain.corpus import load_corpus
from humanagain.embeddings import HashingEmbedding
from humanagain.profile import load_profile
from humanagain.retriever import ExemplarIndex, build_exemplars, extract_exemplars
from tests.factories import write_corpus_file, write_profile

LONG = "고양이는 창가에서 오래도록 밥을 먹고 난 뒤에 조용히 잠이 들었다. " * 3
SHORT = "짧은 글."


def test_extract_only_train_paragraphs_with_min_length(tmp_path):
    write_profile(tmp_path)
    for name in ("d0", "d1", "d2", "d3", "d4", "d5"):
        write_corpus_file(tmp_path, f"corpus/{name}.md", LONG + "\n\n" + SHORT)
    profile = load_profile(tmp_path)
    docs = load_corpus(profile)
    train = [d for d in docs if d.split == "train"]
    assert train, "fixture must include at least one train doc"
    ex = extract_exemplars(docs, "ko")
    train_ids = {d.doc_id for d in train}
    assert {doc_id for doc_id, _, _ in ex} <= train_ids
    assert all(len(text.strip()) >= 80 for _, _, text in ex)
    assert all(text.strip() != SHORT for _, _, text in ex)


def test_index_search_ranks_related_first(tmp_path):
    write_profile(tmp_path)
    write_corpus_file(tmp_path, "corpus/food.md", ("고양이 밥 생선 이야기 " * 12))
    write_corpus_file(tmp_path, "corpus/dev.md", ("자바스크립트 함수 컴파일러 디버깅 이야기 " * 12))
    profile = load_profile(tmp_path)
    emb = HashingEmbedding(dim=64)
    ex = build_exemplars(load_corpus(profile), emb)
    idx = ExemplarIndex(ex, emb)
    hits = idx.search("고양이 생선 밥", k=1)
    assert hits and "고양이" in hits[0].text


def test_analyze_writes_exemplars_idx(tmp_path):
    write_profile(tmp_path)
    write_corpus_file(tmp_path, "corpus/a.md", LONG)
    analyze_profile(tmp_path)
    lines = (tmp_path / "exemplars.idx").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert set(row) == {"doc_id", "paragraph_index", "text", "vector"} and row["paragraph_index"] == 0
