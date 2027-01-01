from __future__ import annotations

import argparse
from pathlib import Path

from dotenv import load_dotenv

from rag.embeddings import DEFAULT_EMBEDDING_MODEL
from rag.pipeline import DEFAULT_INDEX_DIR, DEFAULT_PDF_DIR, build_rag_index


def main() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    load_dotenv(base_dir / ".env")

    parser = argparse.ArgumentParser(
        description="Build the AgentCore RAG vector index from PDF form examples."
    )
    parser.add_argument(
        "--pdf-dir",
        type=Path,
        default=DEFAULT_PDF_DIR,
        help=f"Directory containing source PDFs (default: {DEFAULT_PDF_DIR})",
    )
    parser.add_argument(
        "--index-dir",
        type=Path,
        default=DEFAULT_INDEX_DIR,
        help=f"Directory to save the vector index (default: {DEFAULT_INDEX_DIR})",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=1200,
        help="Maximum characters per chunk (default: 1200)",
    )
    parser.add_argument(
        "--overlap",
        type=int,
        default=150,
        help="Overlap characters between split chunks (default: 150)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=DEFAULT_EMBEDDING_MODEL,
        help=f"Gemini embedding model (default: {DEFAULT_EMBEDDING_MODEL})",
    )
    args = parser.parse_args()

    print(f"Building RAG index from: {args.pdf_dir}", flush=True)
    store = build_rag_index(
        pdf_dir=args.pdf_dir,
        index_dir=args.index_dir,
        max_chars=args.max_chars,
        overlap=args.overlap,
        embedding_model=args.model,
        on_progress=lambda done, total: print(
            f"  Embedded {done}/{total} chunks...", flush=True
        ),
    )
    stats = store.stats()
    print(f"Index saved to: {args.index_dir}")
    print(f"  PDFs indexed   : {stats['source_file_count']}")
    print(f"  Pages loaded   : {stats['page_count']} (empty/OCR: {stats['empty_page_count']})")
    print(f"  Chunks stored  : {stats['chunk_count']}")
    print(f"  Embedding model: {stats['embedding_model']} (dim={stats['embedding_dim']})")


if __name__ == "__main__":
    main()
