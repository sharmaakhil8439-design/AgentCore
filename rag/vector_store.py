from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

VECTORS_FILENAME = "embeddings.npz"
CHUNKS_FILENAME = "chunks.json"
META_FILENAME = "index_meta.json"


def _l2_normalize(matrix: np.ndarray) -> np.ndarray:
    if matrix.size == 0:
        return matrix.astype(np.float32)
    arr = np.asarray(matrix, dtype=np.float32)
    if arr.ndim == 1:
        norm = float(np.linalg.norm(arr))
        return arr if norm == 0.0 else arr / norm
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms = np.where(norms == 0.0, 1.0, norms)
    return arr / norms


class LocalVectorStore:
    """
    Lightweight persistent vector store backed by NumPy and JSON.

    Vectors are L2-normalized so cosine similarity reduces to a dot product.
    """

    def __init__(
        self,
        embeddings: np.ndarray,
        chunks: list[dict[str, Any]],
        metadata: dict[str, Any] | None = None,
    ) -> None:
        arr = np.asarray(embeddings, dtype=np.float32)
        if arr.ndim == 1 and len(chunks) == 1:
            arr = arr.reshape(1, -1)
        if len(chunks) != (0 if arr.size == 0 else arr.shape[0]):
            raise ValueError(
                f"Chunk count ({len(chunks)}) does not match embedding rows "
                f"({0 if arr.size == 0 else arr.shape[0]})."
            )

        self.embeddings = _l2_normalize(arr)
        self.chunks = list(chunks)
        self.metadata = dict(metadata or {})

    @property
    def embedding_dim(self) -> int:
        if self.embeddings.ndim != 2 or self.embeddings.size == 0:
            return 0
        return int(self.embeddings.shape[1])

    @property
    def embedding_model(self) -> str | None:
        model = self.metadata.get("embedding_model")
        return str(model) if model else None

    def save(self, index_dir: str | Path) -> Path:
        """Persist embeddings, chunk payloads, and metadata to index_dir."""
        target = Path(index_dir).expanduser().resolve()
        target.mkdir(parents=True, exist_ok=True)

        source_files = sorted(
            {
                str(chunk.get("source_file"))
                for chunk in self.chunks
                if chunk.get("source_file")
            }
        )

        meta = {
            **self.metadata,
            "chunk_count": len(self.chunks),
            "embedding_dim": self.embedding_dim,
            "source_file_count": len(source_files),
            "source_files": source_files,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

        np.savez_compressed(target / VECTORS_FILENAME, embeddings=self.embeddings)
        (target / CHUNKS_FILENAME).write_text(
            json.dumps(self.chunks, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (target / META_FILENAME).write_text(
            json.dumps(meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.metadata = meta
        return target

    @classmethod
    def exists(cls, index_dir: str | Path) -> bool:
        target = Path(index_dir).expanduser().resolve()
        return (
            (target / VECTORS_FILENAME).is_file()
            and (target / CHUNKS_FILENAME).is_file()
            and (target / META_FILENAME).is_file()
        )

    @classmethod
    def load(cls, index_dir: str | Path) -> LocalVectorStore:
        """Load a previously saved vector store from index_dir."""
        target = Path(index_dir).expanduser().resolve()
        if not cls.exists(target):
            raise FileNotFoundError(
                f"RAG index not found at {target}. Run: python -m rag.build_index"
            )

        with np.load(target / VECTORS_FILENAME) as data:
            embeddings = np.asarray(data["embeddings"], dtype=np.float32)

        chunks = json.loads((target / CHUNKS_FILENAME).read_text(encoding="utf-8"))
        metadata = json.loads((target / META_FILENAME).read_text(encoding="utf-8"))
        return cls(embeddings=embeddings, chunks=chunks, metadata=metadata)

    def search(
        self,
        query_vector: np.ndarray,
        top_k: int = 5,
        min_score: float = 0.0,
    ) -> list[dict[str, Any]]:
        """Return the top_k most similar chunks scored by cosine similarity."""
        if top_k < 1:
            raise ValueError("top_k must be at least 1")
        if not self.chunks or self.embeddings.size == 0:
            return []

        query = _l2_normalize(np.asarray(query_vector, dtype=np.float32).reshape(-1))
        if query.shape[0] != self.embedding_dim:
            raise ValueError(
                f"Query embedding dimension ({query.shape[0]}) does not match "
                f"index dimension ({self.embedding_dim}). Rebuild the RAG index."
            )

        scores = self.embeddings @ query
        ranked_indices = np.argsort(scores)[::-1]

        results: list[dict[str, Any]] = []
        for idx in ranked_indices:
            score = float(scores[idx])
            if score < min_score:
                break
            chunk = dict(self.chunks[int(idx)])
            chunk["score"] = round(score, 4)
            results.append(chunk)
            if len(results) >= top_k:
                break

        return results

    def stats(self) -> dict[str, Any]:
        """Return summary statistics about the loaded index."""
        source_files = sorted(
            {
                str(chunk.get("source_file"))
                for chunk in self.chunks
                if chunk.get("source_file")
            }
        )
        return {
            "ready": True,
            "chunk_count": len(self.chunks),
            "embedding_dim": self.embedding_dim,
            "embedding_model": self.embedding_model,
            "source_file_count": len(source_files),
            "source_files": source_files,
            "pdf_dir": self.metadata.get("pdf_dir"),
            "max_chars": self.metadata.get("max_chars"),
            "overlap": self.metadata.get("overlap"),
            "page_count": self.metadata.get("page_count"),
            "empty_page_count": self.metadata.get("empty_page_count"),
            "updated_at": self.metadata.get("updated_at"),
        }
