from dataclasses import dataclass, field
from typing import Literal

Severity = Literal["hard", "soft", "info"]
BlockKind = Literal["heading", "paragraph", "list", "quote", "code", "table", "frontmatter"]
PROSE_KINDS: frozenset[BlockKind] = frozenset({"heading", "paragraph", "list"})


@dataclass(frozen=True)
class Span:
    start: int
    end: int


@dataclass(frozen=True)
class ProtectedSpan:
    span: Span
    kind: Literal["number", "date", "quote", "url", "entity"]
    text: str


@dataclass(frozen=True)
class Sentence:
    text: str
    span: Span


@dataclass
class Paragraph:
    text: str
    sentences: list[Sentence]
    protected: list[ProtectedSpan]


@dataclass
class Block:
    kind: BlockKind
    text: str
    paragraph: Paragraph | None = None


@dataclass
class Document:
    language: Literal["ko", "en"]
    blocks: list[Block]


@dataclass
class Finding:
    type: str
    message: str
    severity: Severity = "soft"
    hint: str = ""
    span: Span | None = None
    text: str | None = None
    metric: str | None = None
    observed: float | None = None
    expected: tuple[float | None, float | None] | None = None


@dataclass
class CriticResult:
    critic: str
    target: str
    severity: Severity
    passed: bool
    score: float
    findings: list[Finding] = field(default_factory=list)
    metrics: dict[str, float] = field(default_factory=dict)
