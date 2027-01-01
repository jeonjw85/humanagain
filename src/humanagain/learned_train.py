import argparse
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from humanagain.corpus import load_corpus
from humanagain.critic.learned import (
    FEATURE_VERSION,
    MIN_AUC,
    LearnedModel,
    extract_features,
    feature_names,
)
from humanagain.embeddings import EmbeddingProvider, embedder_from_env
from humanagain.hard_negatives import load_hard_negatives
from humanagain.profile import Profile, load_profile
from humanagain.providers import LLMProvider, LLMRequest, provider_from_env
from humanagain.retriever import MIN_EXEMPLAR_CHARS
from humanagain.splitter import split_document, split_paragraph

PARAPHRASE_PROMPT = "다음 글을 같은 내용으로, 매끄럽고 균일한 AI 문체로 다시 써라. 본문만 출력하라.\n\n"
SCRATCH_PROMPT = "다음 주제로 한 문단의 글을 써라. 본문만 출력하라.\n\n주제: "
TEST_PERCENT = 20


@dataclass(frozen=True)
class TrainingPair:
    text: str
    label: int
    group: str


def _is_test_group(group: str) -> bool:
    return int(hashlib.sha1(group.encode()).hexdigest(), 16) % 100 < TEST_PERCENT


def build_training_pairs(
    profile: Profile,
    provider: LLMProvider,
    model: str,
    max_positives: int = 200,
    hard_negatives: Sequence[str] = (),
) -> list[TrainingPair]:
    positives: list[tuple[str, str]] = []
    for doc in load_corpus(profile):
        if doc.split != "train":
            continue
        for block in split_document(doc.text).blocks:
            if block.kind != "paragraph":
                continue
            text = block.text
            if len(text.strip()) < MIN_EXEMPLAR_CHARS:
                continue
            positives.append((doc.doc_id, text))
            if len(positives) >= max_positives:
                break
        if len(positives) >= max_positives:
            break

    pairs: list[TrainingPair] = []
    for i, (doc_id, text) in enumerate(positives):
        pairs.append(TrainingPair(text=text, label=1, group=doc_id))
        for prompt, group in (
            (PARAPHRASE_PROMPT + text, doc_id),
            (SCRATCH_PROMPT + text[:60], f"scratch:{i}"),
        ):
            results = provider.complete(LLMRequest(
                messages=[{"role": "user", "content": prompt}],
                model=model,
                temperature=0.7,
                n=1,
            ))
            if results and results[0].strip():
                pairs.append(TrainingPair(text=results[0].strip(), label=0, group=group))
    for i, text in enumerate(hard_negatives):
        if text.strip():
            pairs.append(TrainingPair(text=text, label=0, group=f"hard:{i}"))
    return pairs


def train_learned_critic(
    profile: Profile,
    provider: LLMProvider,
    model: str,
    embedder: EmbeddingProvider,
    out_path: Path,
    min_auc: float = MIN_AUC,
    seed: int = 0,
    hard_negatives: Sequence[str] = (),
    max_positives: int = 200,
) -> LearnedModel:
    try:
        from sklearn.linear_model import LogisticRegression
        from sklearn.metrics import roc_auc_score
    except ImportError as exc:
        raise RuntimeError("scikit-learn이 필요합니다") from exc

    pairs = build_training_pairs(
        profile,
        provider,
        model,
        max_positives=max_positives,
        hard_negatives=hard_negatives,
    )
    dims = embedder.embed(["dimension probe"])
    embedding_dim = len(dims[0]) if dims else 0
    n_features = len(feature_names(embedding_dim))

    X: list[list[float]] = []
    y: list[int] = []
    groups: list[str] = []
    for pair in pairs:
        para = split_paragraph(pair.text)
        X.append(extract_features(para, profile.language, profile.rules, embedder))
        y.append(pair.label)
        groups.append(pair.group)

    train_idx = [i for i, g in enumerate(groups) if not _is_test_group(g)]
    test_idx = [i for i, g in enumerate(groups) if _is_test_group(g)]

    def _safe_proba(clf, rows: list[list[float]]) -> list[float]:
        proba = clf.predict_proba(rows)
        classes = list(clf.classes_)
        col = classes.index(1) if 1 in classes else 0
        return [float(row[col]) for row in proba]

    weights: tuple[float, ...] = tuple(0.0 for _ in range(n_features))
    bias = 0.0
    auc = 0.5
    train_classes = {y[i] for i in train_idx}
    test_classes = {y[i] for i in test_idx}

    if train_idx and len(train_classes) >= 2:
        clf = LogisticRegression(max_iter=1000, random_state=seed)
        clf.fit([X[i] for i in train_idx], [y[i] for i in train_idx])
        weights = tuple(float(w) for w in clf.coef_[0])
        bias = float(clf.intercept_[0])
        if test_idx and len(test_classes) >= 2:
            probs = _safe_proba(clf, [X[i] for i in test_idx])
            auc = float(roc_auc_score([y[i] for i in test_idx], probs))

    model_obj = LearnedModel(
        weights=weights,
        bias=bias,
        embedding_dim=embedding_dim,
        active=auc >= min_auc,
        metadata={
            "auc": auc,
            "feature_version": FEATURE_VERSION,
            "n_train": len(train_idx),
            "n_test": len(test_idx),
            "min_auc": min_auc,
        },
    )
    model_obj.save(out_path)
    return model_obj


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="humanagain-train-critic")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--model", default=None, help="OpenCode provider/model spec")
    parser.add_argument("--generator-model", default=None)
    parser.add_argument("--min-auc", type=float, default=MIN_AUC)
    parser.add_argument("--max-positives", type=int, default=200)
    parser.add_argument("--hard-negatives", default=None, help="JSONL file of rewriter outputs to add as label 0")
    args = parser.parse_args(argv)
    profile = load_profile(Path(args.profile))
    from humanagain.pipeline import resolve_provider_and_model

    provider, model_name = resolve_provider_and_model(args.model)
    generator = args.generator_model or model_name
    if not generator:
        parser.error("--generator-model is required when --model is not given")
    embedder = embedder_from_env()
    hard = load_hard_negatives(Path(args.hard_negatives)) if args.hard_negatives else []
    model = train_learned_critic(
        profile,
        provider,
        generator,
        embedder,
        Path(args.out),
        min_auc=args.min_auc,
        max_positives=args.max_positives,
        hard_negatives=hard,
    )
    print(f"auc={model.metadata.get('auc')} active={model.active}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
