from typing import Protocol

from humanagain.models import BlockKind, CriticResult, Paragraph


class Critic(Protocol):
    name: str

    def evaluate(self, paragraph: Paragraph, *, block_kind: BlockKind = "paragraph") -> CriticResult: ...
