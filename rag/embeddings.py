from __future__ import annotations

import os
import re
import time
from typing import Callable, Sequence

import numpy as np
from google import genai
from google.genai import types

DEFAULT_EMBEDDING_MODEL = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
DEFAULT_BATCH_SIZE = 32


def _extract_retry_delay(exc: Exception) -> float | None:
    """Parse retry delay seconds from a Gemini 429 RESOURCE_EXHAUSTED error."""
    message = str(exc)
    match = re.search(r"retry in (\d+(?:\.\d+)?)s", message, flags=re.IGNORECASE)
    if match:
        return float(match.group(1))
    match = re.search(r"retryDelay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", message)
    if match:
        return float(match.group(1))
    return None


def _is_rate_limit_error(exc: Exception) -> bool:
    message = str(exc)
    return "429" in message or "RESOURCE_EXHAUSTED" in message


def get_genai_client(api_key: str | None = None) -> genai.Client:
    """Create a Google GenAI client from an explicit key or GEMINI_API_KEY."""
    resolved_key = api_key or os.getenv("GEMINI_API_KEY")
    if not resolved_key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing. Set it in your environment or .env file."
        )
    return genai.Client(api_key=resolved_key)


def _embed_batch(
    client: genai.Client,
    texts: Sequence[str],
    model: str,
    task_type: str,
    max_retries: int = 6,
) -> list[list[float]]:
    last_error: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            response = client.models.embed_content(
                model=model,
                contents=list(texts),
                config=types.EmbedContentConfig(task_type=task_type),
            )
            if not response.embeddings:
                raise RuntimeError(f"Gemini returned no embeddings for model {model}.")
            return [list(item.values) for item in response.embeddings]
        except Exception as exc:
            last_error = exc
            if attempt == max_retries:
                break
            if _is_rate_limit_error(exc):
                delay = _extract_retry_delay(exc)
                wait_seconds = (delay + 2.0) if delay is not None else min(65.0, 15.0 * attempt)
                print(
                    f"Rate limited by Gemini API (429). Waiting {wait_seconds:.1f}s "
                    f"before retry {attempt}/{max_retries - 1}...",
                    flush=True,
                )
            else:
                wait_seconds = 1.5 * attempt
            time.sleep(wait_seconds)

    raise RuntimeError(
        f"Failed to embed batch of {len(texts)} texts using {model}: {last_error}"
    ) from last_error


def embed_texts(
    texts: Sequence[str],
    client: genai.Client | None = None,
    model: str = DEFAULT_EMBEDDING_MODEL,
    task_type: str = "RETRIEVAL_DOCUMENT",
    batch_size: int = DEFAULT_BATCH_SIZE,
    on_progress: Callable[[int, int], None] | None = None,
) -> np.ndarray:
    """
    Embed a sequence of texts into a float32 NumPy matrix of shape (N, D).

    Uses RETRIEVAL_DOCUMENT by default for indexing chunks.
    """
    if not texts:
        return np.empty((0, 0), dtype=np.float32)
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")

    active_client = client or get_genai_client()
    vectors: list[list[float]] = []
    total = len(texts)

    for start in range(0, total, batch_size):
        batch = texts[start : start + batch_size]
        vectors.extend(
            _embed_batch(
                client=active_client,
                texts=batch,
                model=model,
                task_type=task_type,
            )
        )
        if on_progress is not None:
            on_progress(len(vectors), total)

    return np.asarray(vectors, dtype=np.float32)


def embed_query(
    query: str,
    client: genai.Client | None = None,
    model: str = DEFAULT_EMBEDDING_MODEL,
) -> np.ndarray:
    """Embed a single search query using RETRIEVAL_QUERY task type."""
    cleaned = query.strip()
    if not cleaned:
        raise ValueError("Query text cannot be empty.")

    matrix = embed_texts(
        texts=[cleaned],
        client=client,
        model=model,
        task_type="RETRIEVAL_QUERY",
        batch_size=1,
    )
    return matrix[0]
