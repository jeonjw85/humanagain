import pytest

from humanagain.corpus import CorpusError, load_corpus
from humanagain.profile import load_profile
from tests.factories import write_corpus_file, write_profile


def test_load_corpus_cutoff_frontmatter_and_split(tmp_path):
    write_profile(tmp_path, cutoff="2021-12-31",
                  sources=[{"path": "corpus/**/*", "license": "own", "years": [2010, 2020]}])
    write_corpus_file(tmp_path, "corpus/a.md", "---\nyear: 2022\n---\n너무 늦은 글")
    write_corpus_file(tmp_path, "corpus/b.md", "---\nyear: 2019\n---\n본문 하나")
    write_corpus_file(tmp_path, "corpus/c.txt", "본문 둘")
    docs = load_corpus(load_profile(tmp_path))
    assert sorted(d.doc_id for d in docs) == ["corpus/b", "corpus/c"]
    assert {d.doc_id: d.year for d in docs} == {"corpus/b": 2019, "corpus/c": 2020}
    assert {d.split for d in docs} <= {"train", "eval"}
    assert all(d.text.strip() in ("본문 하나", "본문 둘") for d in docs)


def test_empty_source_skipped_and_no_docs_raises(tmp_path):
    write_profile(tmp_path, sources=[{"path": "corpus/missing/*", "license": "own", "years": [2010, 2020]}])
    with pytest.raises(CorpusError):
        load_corpus(load_profile(tmp_path))


def test_split_for_is_deterministic():
    from humanagain.corpus import split_for
    assert all(split_for(f"doc{i}") in ("train", "eval") for i in range(50))
    assert split_for("doc1") == split_for("doc1")
