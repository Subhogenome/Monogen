"""
utils/file_reader.py
--------------------
Extract plain text from uploaded source documents.

Supported:
    PDF   → pdfplumber
    DOCX  → python-docx
    XLSX  → pandas + openpyxl
    CSV   → pandas
    TXT / MD → raw UTF-8

Public API:
    read_uploaded_file(uploaded_file) -> str
    save_uploads_to_tmp(uploaded_files) -> list[str]   (paths for pipeline use)
"""

import io
import os
import tempfile
import logging

import pdfplumber

log = logging.getLogger(__name__)


def _read_pdf(raw: bytes) -> str:
    try:
        with pdfplumber.open(io.BytesIO(raw)) as pdf:
            return "\n\n".join(p.extract_text() or "" for p in pdf.pages)
    except Exception as exc:
        return f"PDF extraction failed: {exc}"


def _read_docx(raw: bytes) -> str:
    try:
        import docx as _docx
        doc = _docx.Document(io.BytesIO(raw))
        return "\n".join(p.text for p in doc.paragraphs)
    except Exception as exc:
        return f"DOCX extraction failed: {exc}"


def _read_xlsx(raw: bytes) -> str:
    try:
        import pandas as pd
        return pd.read_excel(io.BytesIO(raw)).to_string(index=False)
    except Exception as exc:
        return f"XLSX extraction failed: {exc}"


def _read_csv(raw: bytes) -> str:
    try:
        import pandas as pd
        return pd.read_csv(io.BytesIO(raw)).to_string(index=False)
    except Exception as exc:
        return f"CSV extraction failed: {exc}"


def read_uploaded_file(uploaded_file) -> str:
    """
    Extract text from a Streamlit UploadedFile.
    Returns the plain-text content as a string.
    """
    fname = uploaded_file.name.lower()
    raw   = uploaded_file.getvalue()

    if fname.endswith(".pdf"):
        return _read_pdf(raw)
    if fname.endswith(".docx"):
        return _read_docx(raw)
    if fname.endswith((".xlsx", ".xls")):
        return _read_xlsx(raw)
    if fname.endswith(".csv"):
        return _read_csv(raw)

    # Plain text fallback (TXT, MD, etc.)
    return raw.decode("utf-8", errors="ignore")


def save_uploads_to_tmp(uploaded_files) -> list[str]:
    """
    Write each UploadedFile to a temp directory and return the file paths.
    Callers are responsible for cleaning up the temp directory if needed.
    Used when the pipeline needs actual file paths (not in-memory bytes).
    """
    tmp_dir = tempfile.mkdtemp(prefix="monogen_")
    paths   = []
    for uf in uploaded_files:
        dest = os.path.join(tmp_dir, uf.name)
        with open(dest, "wb") as f:
            f.write(uf.getbuffer())
        paths.append(dest)
    return paths
