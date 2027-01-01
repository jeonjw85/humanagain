import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from humanagain.embeddings import EmbeddingError, EmbeddingProvider
from humanagain.metrics import compute_metrics
from humanagain.models import BlockKind, CriticResult, Finding, Paragraph
from humanagain.profile import Profile, RulePack

STYLOMETRIC_FEATURES: tuple[str, ...] = (
    "sentence_count",
    "word_count",
    "sentence_len_mean",
    "sentence_len_stdev",
    "filler_ratio",
    "hedge_ratio",
    "em_dash_count",
    "ellipsis_count",
    "opener_diversity",
    "tricolon_count",
    "bullet_symmetry_cv",
)
FEATURE_VERSION = 1
MIN_AUC = 0.7


def stylometric_feature_vector(paragraph: Paragraph, language: str, rules: RulePack) -> list[float]:
    m = compute_metrics(paragraph, language, rules, block_kind="paragraph")
    return [
        float(m.sentence_count),
        float(m.word_count),
        float(m.sentence_len_mean),
        float(m.sentence_len_stdev),
        float(m.filler_ratio),
        float(m.hedge_ratio),
        float(m.em_dash_count),
        float(m.ellipsis_count),
        float(m.opener_diversity),
        float(m.tricolon_count),
        float(m.bullet_symmetry_cv if m.bullet_symmetry_cv is not None else 0.0),
    ]


def feature_names(dim: int) -> list[str]:
    return list(STYLOMETRIC_FEATURES) + [f"emb_{i}" for i in range(dim)]


def extract_features(
    paragraph: Paragraph,
    language: str,
    rules: RulePack,
    embedder: EmbeddingProvider,
) -> list[float]:
    stylo = stylometric_feature_vector(paragraph, language, rules)
    emb = embedder.embed([paragraph.text])[0]
    return [float(v) for v in stylo] + [float(v) for v in emb]


@dataclass(frozen=True)
class LearnedModel:
    weights: tuple[float, ...]
    bias: float
    embedding_dim: int
    active: bool
    metadata: dict[str, Any]

    def save(self, path: Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "weights": list(self.weights),
            "bias": self.bias,
            "embedding_dim": self.embedding_dim,
            "active": self.active,
            "metadata": self.metadata,
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "LearnedModel":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(
            weights=tuple(float(w) for w in data["weights"]),
            bias=float(data["bias"]),
            embedding_dim=int(data["embedding_dim"]),
            active=bool(data["active"]),
            metadata=dict(data.get("metadata") or {}),
        )


class LearnedCritic:
    name = "learned"

    def __init__(
        self,
        model: LearnedModel,
        profile: Profile,
        embedder: EmbeddingProvider,
        dim: int | None = None,
    ):
        self.model = model
        self.profile = profile
        self.embedder = embedder

    def evaluate(self, paragraph: Paragraph, *, block_kind: BlockKind = "paragraph") -> CriticResult:
        emb = self.embedder.embed([paragraph.text])[0]
        if len(emb) != self.model.embedding_dim:
            raise EmbeddingError(
                f"learned critic 임베딩 차원 불일치(got {len(emb)}, expected {self.model.embedding_dim}); "
                "프로파일 채점기를 다시 학습하세요"
            )
        x = stylometric_feature_vector(paragraph, self.profile.language, self.profile.rules) + [
            float(v) for v in emb
        ]
        if len(x) != len(self.model.weights):
            raise ValueError("feature/weights length mismatch")
        z = sum(w * xi for w, xi in zip(self.model.weights, x)) + self.model.bias
        z = max(-60.0, min(60.0, z))
        score = 1.0 / (1.0 + math.exp(-z))

        findings: list[Finding] = []
        passed = score >= 0.5
        if not passed:
            findings.append(Finding(
                type="learned_humanness",
                message="사람다운 문체 신호가 약합니다",
                severity="soft",
                metric="learned_humanness",
                observed=score,
                expected=(0.5, 1.0),
                hint="문장 리듬과 어휘를 프로파일 예시에 가깝게",
            ))
        return CriticResult(
            critic=self.name,
            target="paragraph",
            severity="soft" if findings else "info",
            passed=passed,
            score=score,
            findings=findings,
            metrics={"learned_humanness": score},
        )


def load_active_critic(profile: Profile, embedder: EmbeddingProvider) -> LearnedCritic | None:
    path = profile.root / "critic" / "model.json"
    if not path.exists():
        return None
    model = LearnedModel.load(path)
    if not model.active:
        return None
    if model.metadata.get("feature_version") != FEATURE_VERSION:
        return None
    return LearnedCritic(model, profile, embedder)
