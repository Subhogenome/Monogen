"""
core/exporter.py
----------------
Export a filled monograph to JSON bytes or a DOCX file.

Public API:
    to_json_bytes(monograph)  -> bytes
    to_docx_bytes(monograph)  -> bytes   (requires python-docx)
"""

import json
import logging
import tempfile
import os

log = logging.getLogger(__name__)

_STATUS_LABEL = {
    "found":     "✅",
    "partial":   "⚡",
    "not_found": "❌",
}


# ── JSON export ────────────────────────────────────────────────────────────────

def to_json_bytes(monograph: dict) -> bytes:
    """Serialize the monograph to pretty-printed UTF-8 JSON bytes."""
    return json.dumps(monograph, indent=2, ensure_ascii=False).encode("utf-8")


# ── DOCX export ────────────────────────────────────────────────────────────────

def to_docx_bytes(monograph: dict) -> bytes:
    """
    Build a Word document from the monograph and return it as bytes.
    Requires python-docx.

    Document structure:
        Title  — document_type
        Heading 1 — section names
        Heading 2 — field labels
        Body      — field values (or 'Not found')
    """
    try:
        from docx import Document
        from docx.shared import Pt, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH
    except ImportError as exc:
        raise RuntimeError(
            "python-docx is required for DOCX export. "
            "Run: pip install python-docx"
        ) from exc

    doc = Document()

    # ── Title ─────────────────────────────────────────────────────────────────
    title = doc.add_heading(monograph.get("document_type", "Monograph"), level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    overall = monograph.get("overall_completeness", 0)
    meta    = monograph.get("metadata", {})
    sources = ", ".join(meta.get("source_files", []))

    doc.add_paragraph(
        f"Overall completeness: {overall:.0%}  |  Sources: {sources}"
    ).runs[0].italic = True

    doc.add_paragraph("")

    # ── Sections ──────────────────────────────────────────────────────────────
    for sec in monograph.get("sections", []):
        sec_name = sec.get("section_name", "Section")
        comp     = sec.get("section_completeness", 0)

        doc.add_heading(f"{sec_name}  ({comp:.0%})", level=1)

        field_meta  = sec.get("_field_meta", {})
        fields_data = sec.get("fields", {})

        if not fields_data:
            doc.add_paragraph("No fields extracted for this section.").italic = True
            continue

        for fk, fv in fields_data.items():
            if not isinstance(fv, dict):
                continue

            label  = field_meta.get(fk, {}).get("label", fk)
            status = fv.get("status", "not_found")
            value  = fv.get("value")
            dtype  = field_meta.get(fk, {}).get("data_type", "string")
            conf   = fv.get("confidence", 0)
            note   = fv.get("note", "")
            icon   = _STATUS_LABEL.get(status, "❓")

            # Field heading
            h = doc.add_heading(f"{icon} {label}", level=2)
            h.runs[0].font.size = Pt(11)

            # Field value
            if value is None:
                p = doc.add_paragraph("Not found in source documents.")
                p.runs[0].italic = True

            elif dtype == "list" and isinstance(value, list):
                for item in value:
                    doc.add_paragraph(str(item), style="List Bullet")

            elif dtype == "boolean" and isinstance(value, dict):
                bval = value.get("value", False)
                doc.add_paragraph("True" if bval else "False")
                if value.get("justification"):
                    doc.add_paragraph(value["justification"]).italic = True

            elif dtype in ("object", "dict") and isinstance(value, dict):
                doc.add_paragraph(json.dumps(value, indent=2))

            else:
                doc.add_paragraph(str(value))

            # Confidence + note as small italic footer
            footer_parts = [f"Confidence: {conf:.0%}"]
            if note:
                footer_parts.append(f"Note: {note}")
            footer = doc.add_paragraph(" | ".join(footer_parts))
            for run in footer.runs:
                run.font.size  = Pt(9)
                run.italic     = True
                run.font.color.rgb = RGBColor(0x80, 0x80, 0x80)

        doc.add_paragraph("")

    # ── Write to temp file and read back as bytes ─────────────────────────────
    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
        tmp_path = tmp.name

    try:
        doc.save(tmp_path)
        with open(tmp_path, "rb") as f:
            return f.read()
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
