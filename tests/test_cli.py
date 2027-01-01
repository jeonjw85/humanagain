from humanagain.cli import main


def test_help_lists_commands(capsys):
    assert main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "rewrite" in out and "analyze" in out


def test_rewrite_cli_end_to_end(tmp_path, monkeypatch, capsys):
    from tests.factories import write_profile
    import json

    write_profile(tmp_path / "profile", rules_yaml="""
banned:
  - pattern: "또한"
    hint: "삭제"
    severity: hard
    max_count: 0
thresholds:
  sentence_len_stdev_min: 0.5
""")
    (tmp_path / "draft.md").write_text("또한 초안 문단이다.", encoding="utf-8")
    clean = "짧다. 이 문장은 길고 자연스럽게 이어지며 다시 길어진다. 끝."

    class _P:
        def complete(self, request):
            return [clean]

    import humanagain.pipeline as pl
    from humanagain.embeddings import HashingEmbedding
    monkeypatch.setattr(pl, "provider_from_env", lambda env=None: _P())
    monkeypatch.setattr(pl, "embedder_from_env", lambda env=None: HashingEmbedding(dim=16))
    out, rep = tmp_path / "out.md", tmp_path / "report.json"
    rc = main(["rewrite", str(tmp_path / "draft.md"), "--profile", str(tmp_path / "profile"), "--out", str(out), "--report", str(rep)])
    assert rc == 0
    assert out.read_text(encoding="utf-8").strip() == clean
    data = json.loads(rep.read_text(encoding="utf-8"))
    assert data["final"] == clean and data["profile"] == "test"


def test_cli_rewrite_reports_embedding_error_cleanly(tmp_path, capsys, monkeypatch):
    from tests.factories import write_profile
    import humanagain.cli as cli
    from humanagain.embeddings import EmbeddingError

    write_profile(tmp_path / "profile")
    (tmp_path / "draft.md").write_text("x", encoding="utf-8")

    def boom(profile, config, model=None):
        raise EmbeddingError("embedder mismatch; re-run analyze")

    monkeypatch.setattr(cli, "build_pipeline_from_env", boom)
    rc = cli.main(["rewrite", str(tmp_path / "draft.md"), "--profile", str(tmp_path / "profile")])
    assert rc == 1 and "embedder mismatch" in capsys.readouterr().err


def test_rewrite_cli_missing_env_returns_1(tmp_path, capsys, monkeypatch):
    from tests.factories import write_profile
    for var in (
        "HUMANAGAIN_LLM_BASE_URL", "HUMANAGAIN_LLM_API_KEY", "HUMANAGAIN_LLM_MODEL",
        "OPENCODE_SESSION_ID",
    ):
        monkeypatch.delenv(var, raising=False)
    write_profile(tmp_path / "profile")
    (tmp_path / "draft.md").write_text("x", encoding="utf-8")
    rc = main(["rewrite", str(tmp_path / "draft.md"), "--profile", str(tmp_path / "profile")])
    assert rc == 1 and capsys.readouterr().err


def test_analyze_cli_accepts_builtin_demo_profile(tmp_path, monkeypatch, capsys):
    import humanagain.cli as cli

    monkeypatch.setenv("HUMANAGAIN_CACHE_DIR", str(tmp_path / "cache"))
    rc = cli.main(["analyze", "--profile", "ko-demo"])
    assert rc == 0
    cached = tmp_path / "cache" / "profiles" / "ko-demo"
    assert (cached / "style.json").exists()
    assert (cached / "exemplars.idx").exists()


def test_rewrite_cli_rejects_invalid_numeric_args(tmp_path, capsys):
    from tests.factories import write_profile

    write_profile(tmp_path / "profile")
    (tmp_path / "draft.md").write_text("x", encoding="utf-8")
    rc = main(["rewrite", str(tmp_path / "draft.md"), "--profile", str(tmp_path / "profile"), "--candidates", "0"])
    assert rc == 2 and "--candidates" in capsys.readouterr().err
    rc2 = main(["rewrite", str(tmp_path / "draft.md"), "--profile", str(tmp_path / "profile"), "--max-rounds", "-1"])
    assert rc2 == 2 and "--max-rounds" in capsys.readouterr().err


def test_rewrite_cli_review_and_report_md(tmp_path, monkeypatch, capsys):
    from tests.factories import write_profile
    import humanagain.cli as cli
    from humanagain.report import ParagraphReport, Report

    write_profile(tmp_path / "profile")
    (tmp_path / "draft.md").write_text("또한 초안이다.", encoding="utf-8")

    class FakePipeline:
        def rewrite_text(self, text):
            pr = ParagraphReport(
                block_index=0, kind="paragraph", original="또한 초안이다.", final="초안이다.", rounds=1,
                passed=True, score=1.0, rolled_back=False, remaining_findings=[], trim_edits=[],
            )
            return Report(
                profile="test", language="ko", mode="rewrite", config={},
                original="또한 초안이다.", final="초안이다.", paragraphs=[pr], trim_edits=[],
                specificity_warnings=[], meta={"model": "m", "rounds_total": 1},
            )

    monkeypatch.setattr(cli, "build_pipeline_from_env", lambda profile, config, model=None: FakePipeline())
    out = tmp_path / "should-not-exist.md"
    rc = cli.main([
        "rewrite", str(tmp_path / "draft.md"), "--profile", str(tmp_path / "profile"),
        "--review", "--out", str(out),
    ])
    assert rc == 0
    assert not out.exists()
    printed = capsys.readouterr().out
    assert "humanagain 리포트" in printed and "- 또한" in printed

    report_md = tmp_path / "report.md"
    rc2 = cli.main([
        "rewrite", str(tmp_path / "draft.md"), "--profile", str(tmp_path / "profile"),
        "--out", str(tmp_path / "out.md"), "--report-md", str(report_md),
    ])
    assert rc2 == 0
    assert "humanagain 리포트" in report_md.read_text(encoding="utf-8")
    assert (tmp_path / "out.md").read_text(encoding="utf-8").strip() == "초안이다."


def test_rewrite_cli_passes_model_spec(tmp_path, monkeypatch, capsys):
    from tests.factories import write_profile
    import humanagain.cli as cli
    from humanagain.report import Report

    write_profile(tmp_path / "profile")
    (tmp_path / "draft.md").write_text("아무 글", encoding="utf-8")
    captured = {}

    class FakePipeline:
        def rewrite_text(self, text):
            return Report(
                profile="test", language="ko", mode="rewrite", config={},
                original=text, final=text, paragraphs=[], trim_edits=[],
                specificity_warnings=[], meta={},
            )

    def fake_build(profile, config, model=None):
        captured["model"] = model
        return FakePipeline()

    monkeypatch.setattr(cli, "build_pipeline_from_env", fake_build)
    rc = cli.main([
        "rewrite", str(tmp_path / "draft.md"),
        "--profile", str(tmp_path / "profile"),
        "--model", "lithos/deepseek-ai/DeepSeek-V4.1-Flash-ultra",
    ])
    assert rc == 0
    assert captured["model"] == "lithos/deepseek-ai/DeepSeek-V4.1-Flash-ultra"
    assert "아무 글" in capsys.readouterr().out
