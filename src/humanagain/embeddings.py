import hashlib
import math
import os
import re
from typing import Mapping, Protocol, Sequence

import httpx

_TOKEN_RE = re.compile(r"[0-9A-Za-z가-힣]+")


class EmbeddingError(RuntimeError):
    pass


class EmbeddingProvider(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbedding:
    def __init__(self, dim: int = 256):
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dim
            for token in _TOKEN_RE.findall(text.lower()):
                digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
                value = int.from_bytes(digest, "big")
                idx = value % self.dim
                sign = 1.0 if (value >> 32) & 1 else -1.0
                vec[idx] += sign
            norm = math.sqrt(sum(v * v for v in vec))
            if norm > 0:
                vec = [v / norm for v in vec]
            out.append(vec)
        return out


class OpenAICompatibleEmbedding:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        client: httpx.Client | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.client = client

    def embed(self, texts: list[str]) -> list[list[float]]:
        payload = {"model": self.model, "input": texts}
        headers = {"Authorization": f"Bearer {self.api_key}"}
        url = f"{self.base_url}/embeddings"
        try:
            if self.client is not None:
                resp = self.client.post(url, json=payload, headers=headers)
            else:
                with httpx.Client() as client:
                    resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()["data"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise EmbeddingError(f"embedding request failed: {exc}") from exc
        ordered = sorted(data, key=lambda row: row.get("index", 0))
        try:
            return [[float(x) for x in row["embedding"]] for row in ordered]
        except (KeyError, TypeError, ValueError) as exc:
            raise EmbeddingError(f"invalid embedding response: {exc}") from exc


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    value = sum(x * y for x, y in zip(a, b)) / (na * nb)
    return max(-1.0, min(1.0, value))


def embedder_from_env(env: Mapping[str, str] | None = None) -> EmbeddingProvider:
    env = os.environ if env is None else env
    base = env.get("HUMANAGAIN_EMBED_BASE_URL")
    key = env.get("HUMANAGAIN_EMBED_API_KEY")
    model = env.get("HUMANAGAIN_EMBED_MODEL")
    if base and key and model:
        return OpenAICompatibleEmbedding(base, key, model)
    return HashingEmbedding()
