import json

import httpx

from humanagain.embeddings import HashingEmbedding, OpenAICompatibleEmbedding, cosine, embedder_from_env


def test_hashing_embedding_deterministic_normalized_and_semantic():
    e = HashingEmbedding(dim=64)
    a, b, c = e.embed(["고양이가 밥을 먹는다", "고양이가 밥을 먹는다", "프로그램을 컴파일한다"])
    assert a == b
    assert abs(sum(x * x for x in a) ** 0.5 - 1.0) < 1e-6
    assert cosine(a, b) == 1.0
    assert cosine(a, e.embed(["고양이가 밥을 먹는다"])[0]) > cosine(a, c)
    assert e.embed([""])[0] == [0.0] * 64


def test_openai_compatible_embedding():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/embeddings")
        body = json.loads(request.content)
        assert body == {"model": "emb-1", "input": ["a", "b"]}
        return httpx.Response(200, json={"data": [
            {"index": 1, "embedding": [0.0, 1.0]},
            {"index": 0, "embedding": [1.0, 0.0]},
        ]})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    emb = OpenAICompatibleEmbedding("http://x/v1", "k", "emb-1", client=client)
    assert emb.embed(["a", "b"]) == [[1.0, 0.0], [0.0, 1.0]]


def test_embedder_from_env():
    assert isinstance(embedder_from_env({}), HashingEmbedding)
    env = {"HUMANAGAIN_EMBED_BASE_URL": "http://x/v1", "HUMANAGAIN_EMBED_API_KEY": "k", "HUMANAGAIN_EMBED_MODEL": "m"}
    assert isinstance(embedder_from_env(env), OpenAICompatibleEmbedding)
