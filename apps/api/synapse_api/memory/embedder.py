"""Embedding backend (guide §08: "Local sentence-transformers
all-MiniLM-L6-v2 produces 384-dimensional vectors").

``LocalEmbedder`` is the only production implementation, matching the
guide's specific model choice. It is lazy-imported (sentence-transformers
pulls in torch) and **unverified in this sandbox**: downloading the model
weights needs huggingface.co, which is outside this sandbox's network
allowlist (same situation as the Groq/Gemini/Claude adapters — correct to
spec, untested live). If the library or model can't be loaded,
``available()`` returns False and callers fall back to lexical-only search
rather than crashing or faking a vector.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

EMBEDDING_DIM = 384


class Embedder(ABC):
    @abstractmethod
    def available(self) -> bool:
        ...

    @abstractmethod
    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        ...


_shared_embedder: "LocalEmbedder | None" = None


def build_embedder() -> "LocalEmbedder":
    """One shared instance per process so the model (if available) is only
    loaded once, not on every deliberation."""
    global _shared_embedder
    if _shared_embedder is None:
        _shared_embedder = LocalEmbedder()
    return _shared_embedder


class LocalEmbedder(Embedder):
    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        self._model_name = model_name
        self._model = None
        self._load_failed = False

    def _ensure_loaded(self) -> None:
        if self._model is not None or self._load_failed:
            return
        try:
            from sentence_transformers import SentenceTransformer  # noqa: PLC0415

            self._model = SentenceTransformer(self._model_name)
        except Exception:
            self._load_failed = True

    def available(self) -> bool:
        self._ensure_loaded()
        return self._model is not None

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        self._ensure_loaded()
        if self._model is None:
            raise RuntimeError("local embedding model is not available")
        return [list(map(float, vec)) for vec in self._model.encode(texts)]
