#!/usr/bin/env python3
"""Helper utilities for converting various file formats to text or images.

Used by preprocess_recipes.py for handling non-standard file formats.
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def docx_to_text(filepath: Path) -> str:
    """Extract text content from a DOCX file.

    Args:
        filepath: Path to the .docx file

    Returns:
        Extracted text with paragraphs separated by double newlines
    """
    from docx import Document

    doc = Document(filepath)

    parts = []

    # Extract paragraphs
    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            parts.append(text)

    # Extract tables
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))

    return "\n\n".join(parts)


def xlsx_to_text(filepath: Path) -> str:
    """Extract text content from an XLSX file.

    Args:
        filepath: Path to the .xlsx file

    Returns:
        Extracted text with rows as pipe-delimited lines
    """
    from openpyxl import load_workbook

    wb = load_workbook(filepath, read_only=True)
    parts = []

    for sheet in wb.worksheets:
        parts.append(f"## {sheet.title}")
        for row in sheet.iter_rows(values_only=True):
            cells = [str(c) if c is not None else "" for c in row]
            if any(cells):
                parts.append(" | ".join(cells))
        parts.append("")

    wb.close()
    return "\n".join(parts)


def csv_to_text(filepath: Path) -> str:
    """Read a CSV file as text.

    Args:
        filepath: Path to the .csv file

    Returns:
        Raw CSV text content
    """
    return filepath.read_text(errors="replace")


def detect_file_type(filepath: Path) -> str:
    """Detect the type category of a file based on extension.

    Returns one of: 'pdf', 'image', 'text', 'docx', 'xlsx', 'csv', 'skip', 'unknown'
    """
    ext = filepath.suffix.lower()

    type_map = {
        ".pdf": "pdf",
        ".jpg": "image", ".jpeg": "image", ".png": "image", ".gif": "image", ".webp": "image",
        ".txt": "text", ".text": "text",
        ".docx": "docx",
        ".xlsx": "xlsx",
        ".csv": "csv",
        ".url": "skip", ".htm": "skip", ".html": "skip", ".lnk": "skip",
    }

    return type_map.get(ext, "unknown")
