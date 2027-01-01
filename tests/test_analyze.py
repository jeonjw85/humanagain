import json

from humanagain.analyze import analyze_profile
from humanagain.cli import main
from tests.factories import write_corpus_file, write_profile


def _setup(tmp_path):
    write_profile(tmp_path)
    write_corpus_file(tmp_path, "corpus/a.md", "첫 문장이다. 두 번째 문장은 조금 더 길게 작성한다.\n\n짧은 문단이다. 여기에 2024년이라는 숫자도 있다.")
    write_corpus_file(tmp_path, "corpus/b.md", "다른 글이다. 문장 길이를 다양하게 만든다. 정말 그렇다.")


def test_analyze_writes_style_json(tmp_path):
    _setup(tmp_path)
    profile = analyze_profile(tmp_path)
    data = json.loads((tmp_path / "style.json").read_text(encoding="utf-8"))
    assert data["language"] == "ko"
    assert data["paragraph_count"] >= 1 and data["sentence_count"] >= 3
    assert set(data["sentence_words"]) >= {"mean", "stdev", "p10", "p50", "p90"}
    assert "p10" in data["sentence_len_stdev"] and "p90" in data["filler_ratio"]
    assert data["ending_styles"].get("한다", 0) > 0
    assert profile.style is not None and profile.style.get_path("sentence_words.mean") is not None


def test_cli_analyze(tmp_path, capsys):
    _setup(tmp_path)
    assert main(["analyze", "--profile", str(tmp_path)]) == 0
    assert "style.json" in capsys.readouterr().out
    assert (tmp_path / "style.json").exists()


def test_cli_analyze_errors_on_empty_corpus(tmp_path, capsys):
    write_profile(tmp_path)
    assert main(["analyze", "--profile", str(tmp_path)]) == 1
    assert capsys.readouterr().err
