import difflib
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from humanagain.models import Finding
from humanagain.trim import TrimEdit


@dataclass(frozen=True)
class DiffOp:
    op: Literal["equal", "replace", "insert", "delete"]
    original: str
    revised: str


@dataclass
class ParagraphReport:
    block_index: int
    kind: str
    original: str
    final: str
    rounds: int
    passed: bool
    score: float
    rolled_back: bool
    remaining_findings: list[Finding]
    trim_edits: list[TrimEdit]


@dataclass
class Report:
    profile: str
    language: str
    mode: str
    config: dict[str, Any]
    original: str
    final: str
    paragraphs: list[ParagraphReport]
    trim_edits: list[TrimEdit]
    specificity_warnings: list[str]
    meta: dict[str, Any]
    document_notes: list[str] = field(default_factory=list)


def word_diff(original: str, final: str) -> list[DiffOp]:
    a, b = original.split(), final.split()
    matcher = difflib.SequenceMatcher(None, a, b)
    ops: list[DiffOp] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        left = " ".join(a[i1:i2])
        right = " ".join(b[j1:j2])
        if tag == "equal":
            ops.append(DiffOp("equal", left, right))
        elif tag == "replace":
            ops.append(DiffOp("replace", left, right))
        elif tag == "insert":
            ops.append(DiffOp("insert", "", right))
        elif tag == "delete":
            ops.append(DiffOp("delete", left, ""))
    return ops


def report_to_dict(report: Report) -> dict[str, Any]:
    return asdict(report)


def render_report_markdown(report: Report) -> str:
    total = len(report.paragraphs)
    passed = sum(1 for p in report.paragraphs if p.passed)
    rolled = sum(1 for p in report.paragraphs if p.rolled_back)
    lines: list[str] = [
        "# humanagain 리포트",
        "",
        f"- profile: {report.profile}",
        f"- language: {report.language}",
        f"- mode: {report.mode}",
        f"- model: {report.meta.get('model', '')}",
        "",
        "## 요약",
        "",
        f"- 통과 {passed}/{total}",
        f"- 롤백 {rolled}",
        f"- trim {len(report.trim_edits)}건",
        f"- rounds_total: {report.meta.get('rounds_total', 0)}",
        "",
        "## 문단별 점수",
        "",
        "| block | kind | rounds | passed | score | rolled_back |",
        "|---|---|---|---|---|---|",
    ]
    for p in report.paragraphs:
        lines.append(
            f"| {p.block_index} | {p.kind} | {p.rounds} | {p.passed} | {p.score:.2f} | {p.rolled_back} |"
        )

    lines += ["", "## 남은 이슈", ""]
    any_issue = False
    for p in report.paragraphs:
        for f in p.remaining_findings:
            if f.severity == "info":
                continue
            any_issue = True
            lines.append(f"- block {p.block_index}: [{f.severity}] {f.message}")
    if not any_issue:
        lines.append("없음")

    lines += ["", "## trim 로그", ""]
    if report.trim_edits:
        for e in report.trim_edits:
            lines.append(f"- {e.matched!r} → {e.replacement!r} ({e.reason})")
    else:
        lines.append("없음")

    lines += ["", "## specificity 경고", ""]
    if report.specificity_warnings:
        lines.extend(f"- {w}" for w in report.specificity_warnings)
    else:
        lines.append("없음")

    lines += ["", "## 문서 패스", ""]
    if report.document_notes:
        lines.extend(f"- {n}" for n in report.document_notes)
    else:
        lines.append("없음")

    lines += ["", "## diff", ""]
    for op in word_diff(report.original, report.final):
        if op.op in ("replace", "delete"):
            lines.append(f"- {op.original}")
        if op.op in ("replace", "insert"):
            lines.append(f"+ {op.revised}")
    return "\n".join(lines) + "\n"
