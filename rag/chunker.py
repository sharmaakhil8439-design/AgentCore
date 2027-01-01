from __future__ import annotations

import re
from typing import Any


def _normalise_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _split_long_block(block: str, max_chars: int, overlap: int) -> list[str]:
    """Split a long paragraph near sentence/word boundaries."""
    pieces: list[str] = []
    remaining = block.strip()

    while len(remaining) > max_chars:
        cut = remaining.rfind(". ", 0, max_chars)
        if cut < int(max_chars * 0.55):
            cut = remaining.rfind(" ", 0, max_chars)
        if cut <= 0:
            cut = max_chars

        piece = remaining[:cut].strip()
        if piece:
            pieces.append(piece)

        next_start = max(0, cut - overlap)
        remaining = remaining[next_start:].strip()

    if remaining:
        pieces.append(remaining)

    return pieces


def chunk_pages(
    pages: list[dict[str, Any]],
    max_chars: int = 1200,
    overlap: int = 150,
) -> list[dict[str, Any]]:
    """
    Convert page records into overlapping, paragraph-aware chunks.

    Each chunk keeps its original PDF filename and page number so retrieval
    results can be traced back to their source.
    """
    if max_chars < 200:
        raise ValueError("max_chars must be at least 200")
    if overlap < 0 or overlap >= max_chars:
        raise ValueError("overlap must be >= 0 and smaller than max_chars")

    chunks: list[dict[str, Any]] = []

    for page in pages:
        text = _normalise_text(str(page.get("text", "")))
        if not text:
            continue

        paragraphs = [
            p.strip() for p in re.split(r"\n\s*\n", text)
            if p.strip()
        ]

        page_chunks: list[str] = []
        current = ""

        for paragraph in paragraphs:
            candidates = (
                [paragraph]
                if len(paragraph) <= max_chars
                else _split_long_block(paragraph, max_chars, overlap)
            )

            for candidate in candidates:
                combined = f"{current}\n\n{candidate}".strip() if current else candidate
                if len(combined) <= max_chars:
                    current = combined
                else:
                    if current:
                        page_chunks.append(current)
                    current = candidate

        if current:
            page_chunks.append(current)

        for local_index, chunk_text in enumerate(page_chunks, start=1):
            chunks.append({
                "chunk_id": (
                    f"{page.get('document_id', page.get('source_file', 'doc'))}"
                    f"_p{page.get('page_number', 0)}_c{local_index}"
                ),
                "document_id": page.get("document_id"),
                "source_file": page.get("source_file"),
                "page_number": page.get("page_number"),
                "text": chunk_text,
                "metadata": {
                    "extraction_method": page.get("extraction_method", "unknown"),
                    "needs_ocr": bool(page.get("needs_ocr", False)),
                    "chunk_index_on_page": local_index,
                },
            })

    return chunks
