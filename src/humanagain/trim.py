import re
from dataclasses import dataclass
from typing import Sequence

from humanagain.models import ProtectedSpan
from humanagain.profile import TrimRule

AGGRESSION_ORDER: dict[str, int] = {"low": 0, "medium": 1, "high": 2}


@dataclass(frozen=True)
class TrimEdit:
    matched: str
    replacement: str
    reason: str


def _protected_spans(protected: Sequence[ProtectedSpan], length: int) -> list[tuple[int, int]]:
    spans = []
    for p in protected:
        start = max(0, min(p.span.start, length))
        end = max(start, min(p.span.end, length))
        if end > start:
            spans.append((start, end))
    spans.sort()
    merged: list[tuple[int, int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _apply_rules(segment: str, rules: Sequence[TrimRule], aggression: str) -> tuple[str, list[TrimEdit]]:
    edits: list[TrimEdit] = []
    current = segment
    level = AGGRESSION_ORDER.get(aggression, 1)
    for rule in rules:
        if AGGRESSION_ORDER.get(rule.aggression, 1) > level:
            continue
        matches = list(re.finditer(rule.pattern, current))
        if not matches:
            continue
        current = re.sub(rule.pattern, lambda _m: rule.replacement, current)
        edits.extend(
            TrimEdit(matched=m.group(0), replacement=rule.replacement, reason=rule.reason)
            for m in matches
        )
    return current, edits


def apply_rule_trim(
    text: str,
    rules: Sequence[TrimRule],
    aggression: str,
    protected: Sequence[ProtectedSpan] = (),
) -> tuple[str, list[TrimEdit]]:
    spans = _protected_spans(protected, len(text))
    if not spans:
        return _apply_rules(text, rules, aggression)

    parts: list[str] = []
    edits: list[TrimEdit] = []
    cursor = 0
    for start, end in spans:
        if start > cursor:
            out, seg_edits = _apply_rules(text[cursor:start], rules, aggression)
            parts.append(out)
            edits.extend(seg_edits)
        parts.append(text[start:end])
        cursor = end
    if cursor < len(text):
        out, seg_edits = _apply_rules(text[cursor:], rules, aggression)
        parts.append(out)
        edits.extend(seg_edits)
    return "".join(parts), edits
