from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from google import genai

from rag.chunker import chunk_pages
from rag.document_loader import load_pdf_directory
from rag.embeddings import DEFAULT_EMBEDDING_MODEL, embed_query, embed_texts
from rag.vector_store import LocalVectorStore

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PDF_DIR = BASE_DIR / "source_pdfs"
DEFAULT_INDEX_DIR = BASE_DIR / "rag_index"


def build_rag_index(
    pdf_dir: str | Path = DEFAULT_PDF_DIR,
    index_dir: str | Path = DEFAULT_INDEX_DIR,
    max_chars: int = 1200,
    overlap: int = 150,
    embedding_model: str = DEFAULT_EMBEDDING_MODEL,
    client: genai.Client | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> LocalVectorStore:
    """
    Build and persist the RAG vector index from all PDFs in pdf_dir.

    Steps: load PDFs -> chunk text -> embed chunks -> save LocalVectorStore.
    """
    resolved_pdf_dir = Path(pdf_dir).expanduser().resolve()
    pages = load_pdf_directory(resolved_pdf_dir)
    if not pages:
        raise ValueError(f"No PDF files found in {resolved_pdf_dir}")

    empty_page_count = sum(1 for page in pages if page.get("needs_ocr"))
    chunks = chunk_pages(pages, max_chars=max_chars, overlap=overlap)
    if not chunks:
        raise ValueError(
            f"Loaded {len(pages)} pages from {resolved_pdf_dir}, "
            "but extracted no text chunks (PDFs may require OCR)."
        )

    texts = [chunk["text"] for chunk in chunks]
    embeddings = embed_texts(
        texts=texts,
        client=client,
        model=embedding_model,
        task_type="RETRIEVAL_DOCUMENT",
        on_progress=on_progress,
    )

    store = LocalVectorStore(
        embeddings=embeddings,
        chunks=chunks,
        metadata={
            "embedding_model": embedding_model,
            "pdf_dir": str(resolved_pdf_dir),
            "page_count": len(pages),
            "empty_page_count": empty_page_count,
            "max_chars": max_chars,
            "overlap": overlap,
        },
    )
    store.save(index_dir)
    return store


def load_rag_index(index_dir: str | Path = DEFAULT_INDEX_DIR) -> LocalVectorStore:
    """Load the persisted RAG index from disk."""
    return LocalVectorStore.load(index_dir)


def retrieve_relevant_chunks(
    query: str,
    top_k: int = 5,
    min_score: float = 0.0,
    index_dir: str | Path = DEFAULT_INDEX_DIR,
    store: LocalVectorStore | None = None,
    client: genai.Client | None = None,
    embedding_model: str | None = None,
) -> list[dict[str, Any]]:
    """Retrieve the top_k most relevant form chunks for a natural-language query."""
    active_store = store or load_rag_index(index_dir)
    model = embedding_model or active_store.embedding_model or DEFAULT_EMBEDDING_MODEL
    query_vector = embed_query(query=query, client=client, model=model)
    return active_store.search(
        query_vector=query_vector,
        top_k=top_k,
        min_score=min_score,
    )


def build_form_query(
    event_name: str,
    event_type: str,
    registration_type: str,
    team_size_min: int = 1,
    team_size_max: int = 1,
) -> str:
    """Build a focused retrieval query from event registration parameters."""
    team_part = (
        f"team registration with {team_size_min} to {team_size_max} members"
        if registration_type == "team"
        else "individual registration"
    )
    return (
        f"Registration form questions, sections, and structure for "
        f"{event_name} ({event_type}), {team_part}."
    )


def format_rag_context(
    results: list[dict[str, Any]],
    max_total_chars: int = 6000,
) -> str:
    """Format retrieved chunks as numbered source references for a prompt."""
    if not results:
        return ""

    blocks: list[str] = []
    total_chars = 0

    for idx, item in enumerate(results, start=1):
        source = item.get("source_file", "unknown.pdf")
        page = item.get("page_number", "?")
        score = item.get("score", 0.0)
        text = str(item.get("text", "")).strip()
        if not text:
            continue

        header = f"[Reference {idx}] {source} (page {page}, similarity {score:.3f})"
        block = f"{header}\n{text}"

        if blocks and total_chars + len(block) > max_total_chars:
            break

        if len(block) > max_total_chars:
            available = max(0, max_total_chars - len(header) - 1)
            block = f"{header}\n{text[:available].rstrip()}"

        blocks.append(block)
        total_chars += len(block) + 2

    return "\n\n".join(blocks)
