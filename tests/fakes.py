from typing import Callable, Sequence

from humanagain.providers import LLMRequest, ProviderError


class FakeProvider:
    def __init__(self, responses: Sequence[list[str]] | Callable[[LLMRequest], list[str]]):
        self._responses = responses
        self.requests: list[LLMRequest] = []

    def complete(self, request: LLMRequest) -> list[str]:
        self.requests.append(request)
        if callable(self._responses):
            return list(self._responses(request))
        if not self._responses:
            raise ProviderError("FakeProvider responses exhausted")
        nxt = self._responses.pop(0)
        if isinstance(nxt, str):
            return [nxt]
        return list(nxt)
