import os
import time
from dataclasses import dataclass, replace
from typing import Callable, Mapping, Protocol, Sequence

import httpx


class ProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class LLMRequest:
    messages: list[dict[str, str]]
    model: str
    temperature: float = 0.7
    n: int = 1


class LLMProvider(Protocol):
    def complete(self, request: LLMRequest) -> list[str]: ...


class OpenAICompatibleProvider:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        client: httpx.Client | None = None,
        max_retries: int = 2,
        sleep: Callable[[float], None] = time.sleep,
        model: str | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.client = client
        self.max_retries = max_retries
        self.sleep = sleep
        self.model = model

    def _post(self, payload: dict, headers: dict) -> httpx.Response:
        url = f"{self.base_url}/chat/completions"
        if self.client is not None:
            return self.client.post(url, json=payload, headers=headers)
        with httpx.Client(timeout=120.0) as client:
            return client.post(url, json=payload, headers=headers)

    def complete(self, request: LLMRequest) -> list[str]:
        if self.model:
            request = replace(request, model=self.model)
        payload = {
            "model": request.model,
            "messages": request.messages,
            "temperature": request.temperature,
            "n": request.n,
        }
        headers = {"Authorization": f"Bearer {self.api_key}"}
        attempt = 0
        last_error = "unknown error"
        while True:
            try:
                resp = self._post(payload, headers)
            except httpx.TransportError as exc:
                last_error = f"transport error: {exc}"
            else:
                status = resp.status_code
                if status < 300:
                    try:
                        choices = resp.json()["choices"]
                        texts = [
                            c["message"]["content"]
                            for c in choices
                            if isinstance(c.get("message", {}).get("content"), str)
                            and c["message"]["content"].strip()
                        ]
                    except (KeyError, TypeError, ValueError) as exc:
                        raise ProviderError(f"invalid provider response: {exc}") from exc
                    if not texts:
                        raise ProviderError("provider returned no choices")
                    return texts
                if status == 429 or status >= 500:
                    last_error = f"HTTP {status}"
                else:
                    raise ProviderError(f"provider HTTP {status}: {resp.text[:200]}")
            if attempt >= self.max_retries:
                raise ProviderError(f"provider request failed after retries: {last_error}")
            self.sleep(0.5 * (attempt + 1))
            attempt += 1


class FallbackProvider:
    def __init__(self, providers: Sequence[LLMProvider]):
        self.providers = list(providers)

    def complete(self, request: LLMRequest) -> list[str]:
        errors: list[str] = []
        for provider in self.providers:
            try:
                return provider.complete(request)
            except ProviderError as exc:
                errors.append(str(exc))
        raise ProviderError("all providers failed: " + "; ".join(errors))


def provider_from_env(env: Mapping[str, str] | None = None) -> LLMProvider:
    env = os.environ if env is None else env
    base = env.get("HUMANAGAIN_LLM_BASE_URL")
    key = env.get("HUMANAGAIN_LLM_API_KEY")
    model = env.get("HUMANAGAIN_LLM_MODEL")
    if not (base and key and model):
        raise ProviderError(
            "HUMANAGAIN_LLM_BASE_URL, HUMANAGAIN_LLM_API_KEY, HUMANAGAIN_LLM_MODEL are required"
        )
    primary: LLMProvider = OpenAICompatibleProvider(base, key, model=model)
    fbase = env.get("HUMANAGAIN_LLM_FALLBACK_BASE_URL")
    fkey = env.get("HUMANAGAIN_LLM_FALLBACK_API_KEY")
    fmodel = env.get("HUMANAGAIN_LLM_FALLBACK_MODEL")
    if fbase and fkey and fmodel:
        return FallbackProvider([primary, OpenAICompatibleProvider(fbase, fkey, model=fmodel)])
    return primary
