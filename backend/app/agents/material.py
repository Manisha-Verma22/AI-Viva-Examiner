"""Reads a short excerpt of a teacher's study material for the question agent."""

from pathlib import Path
from typing import Optional

MAX_CHARS = 20000


def load_excerpt(path: Path) -> Optional[str]:
    try:
        if not path.exists():
            return None

        suffix = path.suffix.lower()

        if suffix == ".txt":
            return path.read_text(encoding="utf-8", errors="ignore")[:MAX_CHARS]

        if suffix == ".pdf":
            try:
                from pypdf import PdfReader  # optional: pip install pypdf
            except ImportError:
                return None

            reader = PdfReader(str(path))
            text = " ".join((page.extract_text() or "") for page in reader.pages[:10])
            return text[:MAX_CHARS] or None

        if suffix == ".docx":
            try:
                from docx import Document  # optional: pip install python-docx
            except ImportError:
                return None

            text = " ".join(p.text for p in Document(str(path)).paragraphs)
            return text[:MAX_CHARS] or None
    except Exception:
        return None

    return None
