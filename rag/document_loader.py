from __future__ import annotations

from pathlib import Path
from typing import Any


def load_pdf_pages(pdf_path: str | Path) -> list[dict[str, Any]]:
    """
    Extract text page-by-page from a PDF.

    Returns records with source_file, page_number and text.
    Empty pages are retained with empty text so extraction gaps are visible.
    """
    path = Path(pdf_path).expanduser().resolve()

    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {path}")
    if path.suffix.lower() != ".pdf":
        raise ValueError(f"Expected a .pdf file, got: {path.suffix}")

    try:
        import fitz  # PyMuPDF
    except ImportError as exc:
        raise RuntimeError(
            "PyMuPDF is required. Install it with: pip install pymupdf"
        ) from exc

    pages: list[dict[str, Any]] = []
    with fitz.open(path) as pdf:
        for page_index, page in enumerate(pdf):
            text = page.get_text("text").strip()
            pages.append({
                "source_file": path.name,
                "source_path": str(path),
                "page_number": page_index + 1,
                "text": text,
                "extraction_method": "pdf_text_layer",
                "needs_ocr": not bool(text),
            })

    return pages


def load_pdf_directory(pdf_dir: str | Path) -> list[dict[str, Any]]:
    """Load all PDFs in a directory in deterministic filename order."""
    directory = Path(pdf_dir).expanduser().resolve()

    if not directory.exists():
        raise FileNotFoundError(f"PDF directory not found: {directory}")
    if not directory.is_dir():
        raise NotADirectoryError(f"Not a directory: {directory}")

    all_pages: list[dict[str, Any]] = []
    for pdf_path in sorted(directory.glob("*.pdf")):
        all_pages.extend(load_pdf_pages(pdf_path))

    return all_pages
