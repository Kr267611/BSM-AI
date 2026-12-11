"""Text embeddings for document search (stored in pgvector).

Claude has no embeddings API, so this uses OpenAI or Gemini, whichever key is
set (EMBEDDING_PROVIDER=auto), or none: then document search is full-text only.
All vectors are DIM long and normalised, so switching provider only needs a
re-embed (done automatically at startup when the model changes).
"""

import math
import os

from . import store
from .config import USD_INR
from .llm.base import Usage

DIM = 1536
BATCH = 64

MODELS = {
    "openai": (os.getenv("EMBED_OPENAI_MODEL", "text-embedding-3-small"), float(os.getenv("EMBED_OPENAI_PRICE", "0.02"))),
    "gemini": (os.getenv("EMBED_GEMINI_MODEL", "gemini-embedding-001"), float(os.getenv("EMBED_GEMINI_PRICE", "0.15"))),
}


class EmbeddingError(Exception):
    pass


def provider() -> str | None:
    choice = os.getenv("EMBEDDING_PROVIDER", "auto").lower()
    has = {"openai": bool(os.getenv("OPENAI_API_KEY")),
           "gemini": bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))}
    if choice in has:
        return choice if has[choice] else None
    if choice == "auto":
        return next((p for p in ("openai", "gemini") if has[p]), None)
    return None


def model_id() -> str | None:
    p = provider()
    return MODELS[p][0] if p else None


def _normalise(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def embed(texts: list[str], kind: str = "document") -> list[list[float]]:
    """kind: 'document' when indexing, 'query' for a search question."""
    p = provider()
    if not p or not texts:
        raise EmbeddingError("Embedding ke liye OPENAI_API_KEY ya GEMINI_API_KEY chahiye")
    model, price = MODELS[p]
    out: list[list[float]] = []
    tokens = 0
    try:
        for i in range(0, len(texts), BATCH):
            batch = texts[i:i + BATCH]
            if p == "openai":
                from openai import OpenAI

                resp = OpenAI().embeddings.create(model=model, input=batch, dimensions=DIM)
                out.extend(d.embedding for d in resp.data)
                tokens += resp.usage.prompt_tokens if resp.usage else 0
            else:
                from google import genai
                from google.genai import types

                resp = genai.Client().models.embed_content(
                    model=model, contents=batch,
                    config=types.EmbedContentConfig(
                        output_dimensionality=DIM,
                        task_type="RETRIEVAL_QUERY" if kind == "query" else "RETRIEVAL_DOCUMENT"))
                out.extend(e.values for e in resp.embeddings)
                tokens += sum(len(t) for t in batch) // 4  # Gemini does not report tokens here
    except Exception as e:
        raise EmbeddingError(f"{p} embedding fail hua: {e}") from e
    cost = tokens * price / 1e6 * USD_INR
    store.record_usage(None, model, p, "embedding", Usage(input_tokens=tokens), cost)
    return [_normalise(list(v)) for v in out]


def to_pg(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.7f}" for x in v) + "]"
