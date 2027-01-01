from humanagain.embeddings import HashingEmbedding
from humanagain.pipeline import Pipeline, PipelineDeps
from humanagain.profile import load_profile
from tests.factories import write_profile
from tests.fakes import FakeProvider

GOOD = "짧다. 이 문장은 길고 자연스럽게 이어지며 다시 길어진다. 끝."
GOOD_NO_DETAIL = "우리는 천천히 걸었다. 그러다 오래된 골목에서 멈춰 서서 한참을 바라보았다."


def _pipe(tmp_path, responses, **cfg):
    write_profile(tmp_path, rules_yaml="""
banned:
  - pattern: "또한"
    hint: "삭제"
    severity: hard
    max_count: 0
thresholds:
  sentence_len_stdev_min: 0.5
""")
    profile = load_profile(tmp_path)
    prov = FakeProvider(responses)
    from humanagain.controller import RewriteConfig
    return Pipeline(profile, PipelineDeps(provider=prov, embedder=HashingEmbedding(dim=32), model="m"), RewriteConfig(**cfg)), prov


def test_rewrites_prose_keeps_non_prose_and_reports(tmp_path):
    text = "\n\n".join([
        "# 제목",
        "또한 초안 문단이다.",
        "```python\nprint('또한')\n```",
        "> 인용은 또한 그대로",
        "| a | b |\n|---|---|\n| 1 | 2 |",
    ])
    pipe, prov = _pipe(tmp_path, [[GOOD]])
    rep = pipe.rewrite_text(text)
    assert GOOD in rep.final and "print('또한')" in rep.final and "> 인용은 또한 그대로" in rep.final
    assert "| a | b |" in rep.final
    assert [p.block_index for p in rep.paragraphs] == [0, 1]      # 제목(통과·스킵) + 문단(재작성)
    assert rep.paragraphs[0].rounds == 0 and rep.paragraphs[1].passed and not rep.paragraphs[1].rolled_back
    assert len(prov.requests) == 1 and rep.meta["model"] == "m"
    assert rep.meta["retrieval"] == "empty" and rep.meta["exemplar_count"] == 0


def test_rule_trim_runs_before_rewrite_and_is_logged(tmp_path):
    pipe, prov = _pipe(tmp_path, [[GOOD]])
    rep = pipe.rewrite_text("매우 또한 초안 문단이다.")
    assert len(rep.trim_edits) == 1 and rep.trim_edits[0].reason
    assert "매우 " not in prov.requests[0].messages[1]["content"].split("[원문]")[1].split("[수정 지시]")[0]


def test_empty_and_non_prose_drafts_make_no_llm_calls(tmp_path):
    pipe, prov = _pipe(tmp_path, [])
    rep = pipe.rewrite_text("")
    assert rep.final == "" and rep.paragraphs == [] and prov.requests == []
    rep2 = pipe.rewrite_text("```\ncode only\n```")
    assert rep2.paragraphs == [] and prov.requests == []
    assert "code only" in rep2.final


def test_specificity_warning_reported(tmp_path):
    pipe, _ = _pipe(tmp_path, [[GOOD_NO_DETAIL]])
    rep = pipe.rewrite_text("또한 초안 문단이다.")
    assert any(w.startswith("block 0:") for w in rep.specificity_warnings)


def test_unfaithful_paragraph_rolls_back_others_continue(tmp_path):
    pipe, _ = _pipe(tmp_path, [["매출이 크게 늘었다."], [GOOD]])
    rep = pipe.rewrite_text("또한 매출은 42% 증가했다.\n\n또한 두 번째 문단이다.")
    assert rep.paragraphs[0].rolled_back and rep.paragraphs[0].final == "또한 매출은 42% 증가했다."
    assert not rep.paragraphs[1].rolled_back and rep.paragraphs[1].final == GOOD


def test_pipeline_removes_duplicate_paragraphs_and_notes(tmp_path):
    pipe, prov = _pipe(tmp_path, [])
    para = "짧다. 이 문장은 길고 자연스럽게 이어지며 다시 길어진다."
    rep = pipe.rewrite_text(para + "\n\n" + para)
    assert rep.final.count("짧다.") == 1
    assert any("중복 문단 제거" in note for note in rep.document_notes)
    assert prov.requests == []


def test_pipeline_flags_repeated_paragraph_openers(tmp_path):
    write_profile(tmp_path, rules_yaml="thresholds:\n  sentence_len_stdev_min: 0.5\n")
    profile = load_profile(tmp_path)
    draft = "\n\n".join([
        "짧다. 이 문장은 길고 자연스럽게 이어지며 다시 길어진다.",
        "짧다. 오늘은 날씨가 좋아서 공원을 한 바퀴 천천히 걸었다.",
        "짧다. 어제는 친구와 오랜만에 저녁을 먹으며 많은 이야기를 나누었다.",
    ])
    alt = "우리는 천천히 걸었다. 그러다 오래된 골목에서 멈춰 서서 한참을 바라보았다."
    prov = FakeProvider([[alt], [alt], [alt]])
    pipe = Pipeline(profile, PipelineDeps(provider=prov, embedder=HashingEmbedding(dim=32), model="m"))
    rep = pipe.rewrite_text(draft)
    assert any("문단 시작 표현이 반복됩니다" in note for note in rep.document_notes)
    assert len(prov.requests) == 3
    assert all("문단 시작 표현이 반복됩니다" in r.messages[1]["content"] for r in prov.requests)
    assert all(p.final == alt for p in rep.paragraphs)


def test_english_pipeline_trims_and_rewrites_without_false_rollback(tmp_path):
    write_profile(tmp_path, language="en", rules_yaml="thresholds:\n  sentence_len_stdev_min: 0.5\n")
    profile = load_profile(tmp_path)
    candidate = "To succeed, we must dig deeply into all of the details."
    prov = FakeProvider([[candidate]])
    pipe = Pipeline(profile, PipelineDeps(provider=prov, embedder=HashingEmbedding(dim=32), model="m"))
    rep = pipe.rewrite_text("In order to succeed, we must delve into the details.")
    assert rep.paragraphs[0].final == candidate
    assert not rep.paragraphs[0].rolled_back
    assert not any(f.type == "banned_phrase" for f in rep.paragraphs[0].remaining_findings)
    assert any(e.matched == "In order to" for e in rep.trim_edits)


def test_build_pipeline_from_env_wires_optional_judge(tmp_path, monkeypatch):
    import humanagain.pipeline as pl
    from humanagain.controller import RewriteConfig

    write_profile(tmp_path)
    profile = load_profile(tmp_path)
    monkeypatch.setattr(pl, "provider_from_env", lambda env=None: FakeProvider([]))
    monkeypatch.setattr(pl, "embedder_from_env", lambda env=None: HashingEmbedding(dim=4))
    monkeypatch.setenv("HUMANAGAIN_FAITHFULNESS_JUDGE", "1")
    pipe = pl.build_pipeline_from_env(profile, RewriteConfig())
    assert pipe.deps.judge is not None


def test_build_pipeline_from_env_enables_judge_from_profile_flag(tmp_path, monkeypatch):
    import humanagain.pipeline as pl
    from humanagain.controller import RewriteConfig

    write_profile(tmp_path, judge=True)
    profile = load_profile(tmp_path)
    monkeypatch.setattr(pl, "provider_from_env", lambda env=None: FakeProvider([]))
    monkeypatch.setattr(pl, "embedder_from_env", lambda env=None: HashingEmbedding(dim=4))
    monkeypatch.delenv("HUMANAGAIN_FAITHFULNESS_JUDGE", raising=False)
    pipe = pl.build_pipeline_from_env(profile, RewriteConfig())
    assert pipe.deps.judge is not None


def test_build_pipeline_from_env_falls_back_to_active_opencode_model(tmp_path, monkeypatch):
    import humanagain.pipeline as pl
    from humanagain.controller import RewriteConfig
    from humanagain.opencode_config import ResolvedModel
    from humanagain.providers import OpenAICompatibleProvider, ProviderError

    write_profile(tmp_path)
    profile = load_profile(tmp_path)
    monkeypatch.setattr(pl, "embedder_from_env", lambda env=None: HashingEmbedding(dim=4))

    def no_env_provider(env=None):
        raise ProviderError("no env")

    monkeypatch.setattr(pl, "provider_from_env", no_env_provider)
    monkeypatch.setattr(pl, "active_opencode_model_spec", lambda: "lithos/deepseek-ai/DeepSeek-V4.1-Flash-ultra")
    monkeypatch.setattr(
        pl,
        "resolve_opencode_model",
        lambda spec: ResolvedModel("lithos", "deepseek-ai/DeepSeek-V4.1-Flash-ultra", "https://api.example/v1", "sk-x"),
    )
    pipe = pl.build_pipeline_from_env(profile, RewriteConfig())
    assert pipe.deps.model == "deepseek-ai/DeepSeek-V4.1-Flash-ultra"
    assert isinstance(pipe.deps.provider, OpenAICompatibleProvider)
    assert pipe.deps.provider.model == "deepseek-ai/DeepSeek-V4.1-Flash-ultra"


def test_build_pipeline_from_env_with_opencode_model(tmp_path, monkeypatch):
    import humanagain.pipeline as pl
    from humanagain.controller import RewriteConfig
    from humanagain.opencode_config import ResolvedModel
    from humanagain.providers import OpenAICompatibleProvider

    write_profile(tmp_path)
    profile = load_profile(tmp_path)
    monkeypatch.setattr(pl, "embedder_from_env", lambda env=None: HashingEmbedding(dim=4))
    monkeypatch.setattr(
        pl,
        "resolve_opencode_model",
        lambda spec: ResolvedModel(
            provider="lithos",
            model="deepseek-ai/DeepSeek-V4.1-Flash-ultra",
            base_url="https://api.example/v1",
            api_key="sk-x",
        ),
    )
    pipe = pl.build_pipeline_from_env(
        profile, RewriteConfig(), model="lithos/deepseek-ai/DeepSeek-V4.1-Flash-ultra"
    )
    assert pipe.deps.model == "deepseek-ai/DeepSeek-V4.1-Flash-ultra"
    assert isinstance(pipe.deps.provider, OpenAICompatibleProvider)
    assert pipe.deps.provider.model == "deepseek-ai/DeepSeek-V4.1-Flash-ultra"
    assert pipe.deps.provider.base_url == "https://api.example/v1"
