from humanagain.corpus import load_corpus
from humanagain.embeddings import HashingEmbedding
from humanagain.evaluator import EvalSample, evaluate_samples, load_eval_set, prepare_eval_set
from humanagain.pipeline import Pipeline, PipelineDeps
from humanagain.profile import load_profile
from tests.factories import write_corpus_file, write_profile
from tests.fakes import FakeProvider

GOOD = "짧다. 이 문장은 길고 자연스럽게 이어지며 다시 길어진다. 끝."
AI1 = "또한 짧다. 이 문장은 길고 자연스럽게 이어지며 다시 길어진다. 끝."
AI2 = "또한 다른 짧다. 이 문장은 길고 자연스럽게 이어지며 다시 길어진다. 끝."


def test_load_eval_set(tmp_path):
    p = tmp_path / "e.jsonl"
    p.write_text('{"sample_id": "s1", "human": "h", "ai_draft": "a"}\n', encoding="utf-8")
    assert load_eval_set(p) == [EvalSample("s1", "h", "a")]


def _pipe(tmp_path, responses):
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
    pipe = Pipeline(profile, PipelineDeps(provider=prov, embedder=HashingEmbedding(dim=16), model="m"))
    from humanagain.critic.rule import RuleCritic
    return pipe, RuleCritic(profile), prov


def test_evaluate_samples_metrics(tmp_path):
    pipe, critic, _ = _pipe(tmp_path, [[GOOD], [GOOD]])
    samples = [EvalSample("s1", "h1", AI1), EvalSample("s2", "h2", AI2)]
    m = evaluate_samples(samples, pipe, critic)
    assert m.n == 2 and m.faithfulness_pass_rate == 1.0
    assert m.rule_pass_rate_before == 0.0 and m.rule_pass_rate_after == 1.0
    assert 0.0 < m.similarity_mean <= 1.0 and len(m.per_sample) == 2
    assert m.to_dict()["n"] == 2


def test_faithfulness_failure_lowers_rate(tmp_path):
    pipe, critic, _ = _pipe(tmp_path, [["숫자 없는 결과"]])
    m = evaluate_samples([EvalSample("s1", "h1", "숫자 42가 있다.")], pipe, critic)
    assert m.faithfulness_pass_rate == 0.0


def test_prepare_eval_set_uses_eval_split_only(tmp_path):
    write_profile(tmp_path)
    for i in range(60):
        write_corpus_file(tmp_path, f"corpus/d{i}.md", ("문장 하나이다. 문장 둘은 조금 더 길게 쓴다. " * 4))
    profile = load_profile(tmp_path)
    docs = load_corpus(profile)
    eval_ids = {d.doc_id for d in docs if d.split == "eval"}
    assert eval_ids, "60개 문서 중 eval 스플릿 문서가 있어야 한다"
    prov = FakeProvider(lambda req: ["AI 말투 문단"])
    samples = prepare_eval_set(profile, prov, model="m", count=2)
    assert samples and len(samples) <= 2
    assert all(s.sample_id.split(":")[0] in eval_ids for s in samples)
    assert all(s.ai_draft == "AI 말투 문단" for s in samples)


def test_eval_cli(tmp_path, monkeypatch, capsys):
    import json
    import humanagain.cli as cli

    pipe, _, _ = _pipe(tmp_path, [[GOOD]])
    evalset = tmp_path / "e.jsonl"
    evalset.write_text(json.dumps({"sample_id": "s1", "human": "h", "ai_draft": AI1}, ensure_ascii=False) + "\n", encoding="utf-8")
    monkeypatch.setattr(cli, "build_pipeline_from_env", lambda profile, config, model=None: pipe)
    rc = cli.main(["eval", "--profile", str(tmp_path), "--evalset", str(evalset)])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["n"] == 1 and data["faithfulness_pass_rate"] == 1.0


def test_write_eval_set_roundtrip(tmp_path):
    from humanagain.evaluator import write_eval_set

    samples = [EvalSample("s1", "h", "a")]
    p = tmp_path / "out.jsonl"
    write_eval_set(p, samples)
    assert load_eval_set(p) == samples


def test_before_uses_same_block_granularity_as_pipeline(tmp_path):
    from humanagain.controller import RewriteConfig
    from humanagain.critic.rule import RuleCritic

    write_profile(tmp_path, rules_yaml="thresholds:\n  connector_repeat_max: 1\n  sentence_len_stdev_min: 0.5\n")
    profile = load_profile(tmp_path)
    para = "짧다. 이 문장은 길고 자연스럽게 이어지며 다시 길어진다. 또한 끝."
    ai_draft = para + "\n\n" + para
    prov = FakeProvider([])
    pipe = Pipeline(profile, PipelineDeps(provider=prov, embedder=HashingEmbedding(dim=16), model="m"), RewriteConfig())
    m = evaluate_samples([EvalSample("s1", "h", ai_draft)], pipe, RuleCritic(profile))
    assert m.rule_pass_rate_before == 1.0
    assert m.rule_pass_rate_after == 1.0
    assert prov.requests == []


def test_prepare_evalset_cli(tmp_path, monkeypatch):
    import json
    import humanagain.cli as cli
    from humanagain.evaluator import EvalSample

    write_profile(tmp_path / "profile")
    captured = {}

    def fake_prepare(profile, provider, model, count=10):
        captured["count"] = count
        captured["model"] = model
        return [EvalSample("s1", "h", "ai draft")]

    monkeypatch.setattr(cli, "resolve_provider_and_model", lambda model: (FakeProvider([]), "m1"))
    monkeypatch.setattr(cli, "prepare_eval_set", fake_prepare)
    out = tmp_path / "evalset.jsonl"
    rc = cli.main([
        "prepare-evalset", "--profile", str(tmp_path / "profile"),
        "--out", str(out), "--count", "3", "--model", "p/m",
    ])
    assert rc == 0
    assert captured == {"count": 3, "model": "m1"}
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert rows == [{"sample_id": "s1", "human": "h", "ai_draft": "ai draft"}]
