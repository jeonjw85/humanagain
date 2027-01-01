import json

from humanagain.evaluator import EvalSample
from humanagain.hard_negatives import (
    collect_hard_negatives,
    load_hard_negatives,
    write_hard_negatives,
)
from humanagain.report import ParagraphReport, Report


class FakePipe:
    def __init__(self, finals):
        self._finals = list(finals)

    def rewrite_text(self, text):
        final = self._finals.pop(0)
        pr = ParagraphReport(
            block_index=0, kind="paragraph", original=text, final=final, rounds=1,
            passed=True, score=1.0, rolled_back=False, remaining_findings=[], trim_edits=[],
        )
        return Report(
            profile="p", language="ko", mode="rewrite", config={}, original=text, final=final,
            paragraphs=[pr], trim_edits=[], specificity_warnings=[], meta={},
        )


def test_collect_write_load_hard_negatives(tmp_path):
    finals = ["  다듬어진 결과 문단이다  ", "짧음", "다듬어진 결과 문단이다"]
    texts = collect_hard_negatives(
        [
            EvalSample("s1", "h", "AI 초안"),
            EvalSample("s2", "h", "AI 초안 2"),
            EvalSample("s3", "h", "AI 초안 3"),
        ],
        FakePipe(finals),
        min_chars=8,
    )
    assert texts == ["다듬어진 결과 문단이다"]
    path = tmp_path / "neg.jsonl"
    write_hard_negatives(path, texts)
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert rows == [{"text": "다듬어진 결과 문단이다"}]
    assert load_hard_negatives(path) == texts
    assert load_hard_negatives(tmp_path / "missing.jsonl") == []


def test_harvest_negatives_cli(tmp_path, monkeypatch, capsys):
    import humanagain.cli as cli
    from tests.factories import write_profile

    write_profile(tmp_path / "profile")
    evalset = tmp_path / "e.jsonl"
    evalset.write_text(json.dumps({"sample_id": "s1", "human": "h", "ai_draft": "AI 초안"}) + "\n", encoding="utf-8")
    out = tmp_path / "neg.jsonl"
    monkeypatch.setattr(
        cli, "build_pipeline_from_env",
        lambda profile, config, model=None: FakePipe(["충분히 긴 하드 네거티브 문단이다"]),
    )
    rc = cli.main([
        "harvest-negatives", "--profile", str(tmp_path / "profile"),
        "--evalset", str(evalset), "--out", str(out), "--min-chars", "5",
    ])
    assert rc == 0
    assert "wrote" in capsys.readouterr().out
    assert load_hard_negatives(out) == ["충분히 긴 하드 네거티브 문단이다"]
