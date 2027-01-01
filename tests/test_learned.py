import math

import pytest

from humanagain.critic.learned import (
    FEATURE_VERSION,
    STYLOMETRIC_FEATURES,
    LearnedCritic,
    LearnedModel,
    extract_features,
    feature_names,
    load_active_critic,
)
from humanagain.embeddings import EmbeddingError, HashingEmbedding
from humanagain.learned_train import build_training_pairs, train_learned_critic
from humanagain.profile import load_profile
from humanagain.splitter import split_paragraph
from tests.factories import write_corpus_file, write_profile
from tests.fakes import FakeProvider

HUMAN = "짧다. 이 문장은 길고 자연스럽게 이어지며 2024년을 말한다. 그리고 끝에서 한 번 더 길어져서 호흡이 살아난다."


def test_feature_vector_length_and_names(tmp_path):
    write_profile(tmp_path)
    profile = load_profile(tmp_path)
    emb = HashingEmbedding(dim=8)
    x = extract_features(split_paragraph(HUMAN), "ko", profile.rules, emb)
    assert len(x) == len(STYLOMETRIC_FEATURES) + 8
    assert feature_names(8)[:len(STYLOMETRIC_FEATURES)] == list(STYLOMETRIC_FEATURES)
    assert all(isinstance(v, float) for v in x)


def test_learned_critic_score_and_finding(tmp_path):
    write_profile(tmp_path)
    profile = load_profile(tmp_path)
    emb = HashingEmbedding(dim=4)
    n = len(STYLOMETRIC_FEATURES) + 4
    weights = [0.0] * n
    weights[STYLOMETRIC_FEATURES.index("filler_ratio")] = -5.0
    model = LearnedModel(weights=tuple(weights), bias=2.0, embedding_dim=4, active=True, metadata={"auc": 0.9})
    critic = LearnedCritic(model, profile, emb)
    dirty = critic.evaluate(split_paragraph("매우 정말 사실 기본적으로 어찌 보면 좋다."))
    clean = critic.evaluate(split_paragraph(HUMAN))
    assert dirty.score < 0.5 and not dirty.passed and dirty.findings[0].type == "learned_humanness"
    assert clean.score > 0.5 and clean.passed and clean.findings == []
    model.save(tmp_path / "m.json")
    loaded = LearnedModel.load(tmp_path / "m.json")
    assert loaded.weights == model.weights and loaded.bias == 2.0


def _corpus(tmp_path):
    write_profile(tmp_path)
    for i in range(60):
        second = HUMAN + " 추가로 이어지는 문장이고 조금 더 길게 쓴다."
        write_corpus_file(tmp_path, f"corpus/d{i}.md", (HUMAN + " " + HUMAN) + "\n\n" + second)
    return load_profile(tmp_path)


def test_train_learned_critic_learns_and_activates(tmp_path):
    profile = _corpus(tmp_path)
    ai_text = "매우 좋은 글이다. 정말 좋은 글이다. 기본적으로 좋은 글이다. 사실 좋은 글이다."
    prov = FakeProvider(lambda req: [ai_text])
    out = tmp_path / "critic" / "model.json"
    model = train_learned_critic(profile, prov, model="m", embedder=HashingEmbedding(dim=16), out_path=out, seed=0)
    assert out.exists() and model.active and model.metadata["auc"] >= 0.7
    assert model.embedding_dim == 16
    critic = load_active_critic(profile, HashingEmbedding(dim=16))
    assert critic is not None and critic.evaluate(split_paragraph(HUMAN + " " + HUMAN)).score > 0.5


def test_train_gate_deactivates_on_unlearnable_data(tmp_path):
    write_profile(tmp_path)
    text = HUMAN + " " + HUMAN
    for i in range(12):
        write_corpus_file(tmp_path, f"corpus/d{i}.md", text)
    profile = load_profile(tmp_path)
    prov = FakeProvider(lambda req: [text])   # 음성이 양성과 완전히 동일 → 학습 불가
    model = train_learned_critic(profile, prov, model="m", embedder=HashingEmbedding(dim=16),
                                 out_path=tmp_path / "critic" / "model.json", seed=0)
    assert not model.active
    assert load_active_critic(profile, HashingEmbedding(dim=16)) is None


def test_build_training_pairs_labels_and_groups(tmp_path):
    profile = _corpus(tmp_path)
    prov = FakeProvider(lambda req: ["AI 응답"])
    pairs = build_training_pairs(profile, prov, model="m", max_positives=3, hard_negatives=["하드 네거티브"])
    humans = [p for p in pairs if p.label == 1]
    ais = [p for p in pairs if p.label == 0]
    assert len(humans) == 3 and len(ais) == 7
    assert sum(1 for p in ais if p.text == "AI 응답") == 6
    assert {p.group for p in ais} == {h.group for h in humans} | {f"scratch:{i}" for i in range(3)} | {"hard:0"}


def test_train_respects_max_positives(tmp_path):
    profile = _corpus(tmp_path)
    ai_text = "매우 좋은 글이다. 정말 좋은 글이다."
    prov = FakeProvider(lambda req: [ai_text])
    model = train_learned_critic(
        profile, prov, model="m", embedder=HashingEmbedding(dim=16),
        out_path=tmp_path / "critic" / "model.json", max_positives=2,
    )
    assert model.metadata["n_train"] + model.metadata["n_test"] == 6


def test_learned_critic_embedding_mismatch_raises_embedding_error(tmp_path):
    write_profile(tmp_path)
    profile = load_profile(tmp_path)
    weights = (0.0,) * (len(STYLOMETRIC_FEATURES) + 4)
    model = LearnedModel(weights=weights, bias=0.0, embedding_dim=4, active=True, metadata={"auc": 0.9})
    critic = LearnedCritic(model, profile, HashingEmbedding(dim=8))
    with pytest.raises(EmbeddingError):
        critic.evaluate(split_paragraph("짧다."))


def test_load_active_critic_rejects_old_feature_version(tmp_path):
    write_profile(tmp_path)
    profile = load_profile(tmp_path)
    weights = (0.0,) * (len(STYLOMETRIC_FEATURES) + 4)
    model = LearnedModel(
        weights=weights, bias=0.0, embedding_dim=4, active=True,
        metadata={"auc": 0.9, "feature_version": FEATURE_VERSION - 1},
    )
    model.save(tmp_path / "critic" / "model.json")
    assert load_active_critic(profile, HashingEmbedding(dim=4)) is None


def test_build_pipeline_from_env_uses_active_learned_critic(tmp_path, monkeypatch):
    profile = _corpus(tmp_path)
    emb = HashingEmbedding(dim=16)
    ai_text = "매우 좋은 글이다. 정말 좋은 글이다. 기본적으로 좋은 글이다. 사실 좋은 글이다."
    prov = FakeProvider(lambda req: [ai_text])
    train_learned_critic(profile, prov, model="m", embedder=emb, out_path=tmp_path / "critic" / "model.json")
    import humanagain.pipeline as pl
    monkeypatch.setattr(pl, "provider_from_env", lambda env=None: prov)
    monkeypatch.setattr(pl, "embedder_from_env", lambda env=None: emb)
    pipe = pl.build_pipeline_from_env(profile, __import__("humanagain.controller", fromlist=["RewriteConfig"]).RewriteConfig())
    assert pipe.config.use_learned and pipe.deps.learned_critic is not None
