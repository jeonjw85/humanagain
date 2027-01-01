import json

import httpx
import pytest

from humanagain.providers import (
    FallbackProvider,
    LLMRequest,
    OpenAICompatibleProvider,
    ProviderError,
    provider_from_env,
)

REQ = LLMRequest(messages=[{"role": "user", "content": "hi"}], model="m1", temperature=0.3, n=2)


def test_openai_compatible_parses_choices():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [
            {"message": {"content": "A"}}, {"message": {"content": "B"}}]})

    p = OpenAICompatibleProvider("http://x/v1", "key", client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda s: None)
    assert p.complete(REQ) == ["A", "B"]
    assert seen["path"].endswith("/chat/completions") and seen["auth"] == "Bearer key"
    assert seen["body"] == {"model": "m1", "messages": REQ.messages, "temperature": 0.3, "n": 2}


def test_retries_on_5xx_then_succeeds():
    calls, sleeps = [], []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(503, json={"error": "busy"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    p = OpenAICompatibleProvider("http://x/v1", "k", client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=sleeps.append)
    assert p.complete(REQ) == ["ok"] and len(calls) == 2 and sleeps == [0.5]


def test_4xx_raises_without_retry_and_empty_choices_raise():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(400, json={"error": "bad"})

    p = OpenAICompatibleProvider("http://x/v1", "k", client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda s: None)
    with pytest.raises(ProviderError):
        p.complete(REQ)
    assert len(calls) == 1
    empty = OpenAICompatibleProvider("http://x/v1", "k", client=httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"choices": []}))), sleep=lambda s: None)
    with pytest.raises(ProviderError):
        empty.complete(REQ)


class Boom:
    def complete(self, request):
        raise ProviderError("boom")


def test_fallback_provider():
    from tests.fakes import FakeProvider
    fb = FakeProvider([["second"]])
    assert FallbackProvider([Boom(), fb]).complete(REQ) == ["second"]
    assert fb.requests == [REQ]
    with pytest.raises(ProviderError):
        FallbackProvider([Boom(), Boom()]).complete(REQ)


def test_provider_from_env():
    with pytest.raises(ProviderError):
        provider_from_env({})
    env = {"HUMANAGAIN_LLM_BASE_URL": "http://x/v1", "HUMANAGAIN_LLM_API_KEY": "k", "HUMANAGAIN_LLM_MODEL": "m"}
    assert isinstance(provider_from_env(env), OpenAICompatibleProvider)
    env2 = dict(env, HUMANAGAIN_LLM_FALLBACK_BASE_URL="http://y/v1", HUMANAGAIN_LLM_FALLBACK_API_KEY="k2", HUMANAGAIN_LLM_FALLBACK_MODEL="m2")
    fb = provider_from_env(env2)
    assert isinstance(fb, FallbackProvider)
    assert fb.providers[0].model == "m" and fb.providers[1].model == "m2"


def test_fallback_provider_uses_its_own_model_name():
    seen_models = []

    def handler(request):
        seen_models.append(json.loads(request.content)["model"])
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    fallback = OpenAICompatibleProvider(
        "http://y/v1", "k2",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda s: None,
        model="fallback-model",
    )
    assert FallbackProvider([Boom(), fallback]).complete(REQ) == ["ok"]
    assert seen_models == ["fallback-model"]
