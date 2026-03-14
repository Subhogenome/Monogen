"""
core/monograph.py
-----------------
Fill a template with content extracted from source documents.

The pipeline runs in two steps:
  1. Collect and concatenate source document text
  2. Fill each template section in parallel — each section gets its own LLM call
     that extracts only the fields defined in that section

Public API:
    async run(template, uploaded_files, progress_cb) -> dict

The returned monograph dict looks like:
{
  "document_type":        "...",
  "overall_completeness": 0.82,
  "sections": [
    {
      "section_name":          "Executive Summary",
      "section_completeness":  0.90,
      "_field_meta":           { "field_key": { "label": "...", "data_type": "..." } },
      "fields": {
        "product_name": {
          "status":     "found",
          "value":      "Ibuprofen 400mg Tablets",
          "confidence": 0.95,
          "note":       ""
        }
      }
    }
  ],
  "metadata": {
    "source_files":    ["file1.pdf"],
    "template_version": "1.0"
  }
}
"""

import asyncio
import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

from config            import MAX_CONTENT_CHARS, MAX_SECTION_WORKERS
from utils.llm         import chat_json
from utils.file_reader import read_uploaded_file

log = logging.getLogger(__name__)

_SYSTEM = (
    "You are a precise medical and scientific writer. "
    "Extract information ONLY from the provided source documents. "
    "Never invent or hallucinate values. "
    "Return ONLY valid JSON — no markdown, no commentary."
)


# ── Source document assembly ───────────────────────────────────────────────────

def _assemble_content(uploaded_files: list, progress_cb=None) -> tuple[str, list[str]]:
    """
    Extract text from all uploaded files and concatenate into a single context string.

    Returns:
        (combined_text, list_of_filenames)
    """
    parts      = []
    filenames  = []

    for uf in uploaded_files:
        text = read_uploaded_file(uf)
        parts.append(f"=== {uf.name} ===\n{text[:MAX_CONTENT_CHARS]}")
        filenames.append(uf.name)
        if progress_cb:
            progress_cb(f"Read: {uf.name}")

    return "\n\n".join(parts), filenames


# ── Section filling ────────────────────────────────────────────────────────────

def _fill_section(section: dict, all_content: str) -> dict:
    """
    Fill a single template section by asking the LLM to extract each field
    from the assembled source-document content.

    Returns a dict with section_name, fields, _field_meta, section_completeness.
    """
    fields_def = section.get("fields", [])
    if not fields_def:
        return {
            "section_name":         section.get("section_name", ""),
            "fields":               {},
            "_field_meta":          {},
            "section_completeness": 0.0,
        }

    # Build a spec dict that tells the LLM exactly what to extract
    field_spec = {
        f["key"]: {
            "label":       f.get("label", f["key"]),
            "description": f.get("description", ""),
            "data_type":   f.get("data_type", "string"),
            "required":    f.get("required", False),
        }
        for f in fields_def
    }

    result = chat_json(
        f"Section: {section['section_name']}\n"
        f"Purpose: {section.get('purpose', '')}\n\n"
        f"For each field below, extract the value from the source documents.\n"
        f"Fields to extract:\n{json.dumps(field_spec, indent=2)}\n\n"
        f"Source documents:\n{all_content[:10_000]}\n\n"
        f"For EACH field key, return:\n"
        f"  status:     'found' | 'partial' | 'not_found'\n"
        f"  value:      the extracted value (null if not found)\n"
        f"  confidence: 0.0 to 1.0\n"
        f"  note:       brief note if value is partial or ambiguous\n\n"
        f"Return JSON:\n"
        f"{{\"fields\": {{\"field_key\": "
        f"{{\"status\":\"found\",\"value\":\"...\",\"confidence\":0.9,\"note\":\"\"}} }} }}",
        system=_SYSTEM,
        max_tokens=2048,
    )

    fields_data: dict = result.get("fields", {}) if isinstance(result, dict) else {}

    # Compute section completeness
    found   = sum(1 for v in fields_data.values()
                  if isinstance(v, dict) and v.get("status") == "found")
    partial = sum(1 for v in fields_data.values()
                  if isinstance(v, dict) and v.get("status") == "partial")
    total   = max(len(fields_def), 1)
    completeness = (found + partial * 0.5) / total

    return {
        "section_name":         section.get("section_name", ""),
        "fields":               fields_data,
        "_field_meta":          field_spec,
        "section_completeness": round(completeness, 3),
    }


# ── Main pipeline ─────────────────────────────────────────────────────────────

async def run(
    template: dict,
    uploaded_files: list,
    progress_cb=None,
) -> dict:
    """
    Fill all template sections from the uploaded source documents.

    Steps:
        1. Extract and assemble source document text
        2. Fill each section in parallel (thread pool)
        3. Compute overall completeness
        4. Return the complete monograph dict

    Args:
        template:       template dict (from core.template)
        uploaded_files: list of Streamlit UploadedFile objects
        progress_cb:    optional callable(message: str)

    Returns:
        Monograph dict.
    """
    # ── Step 1: assemble content ──────────────────────────────────────────────
    all_content, filenames = _assemble_content(uploaded_files, progress_cb)

    sections = template.get("sections", [])
    filled   = [None] * len(sections)

    if progress_cb:
        progress_cb(f"Filling {len(sections)} sections…")

    # ── Step 2: fill sections in parallel ─────────────────────────────────────
    loop = asyncio.get_event_loop()

    with ThreadPoolExecutor(max_workers=MAX_SECTION_WORKERS) as pool:
        future_to_idx = {
            pool.submit(_fill_section, sec, all_content): idx
            for idx, sec in enumerate(sections)
        }
        for future in as_completed(future_to_idx):
            idx = future_to_idx[future]
            try:
                filled[idx] = future.result()
            except Exception as exc:
                log.error("Section fill failed (idx=%d): %s", idx, exc)
                filled[idx] = {
                    "section_name":         sections[idx].get("section_name", ""),
                    "fields":               {},
                    "_field_meta":          {},
                    "section_completeness": 0.0,
                }

            if progress_cb:
                done = sum(1 for f in filled if f is not None)
                progress_cb(
                    f"Sections: {done}/{len(sections)} — "
                    f"{filled[idx]['section_name']}"
                )

    # ── Step 3: overall completeness ─────────────────────────────────────────
    overall = (
        sum(s.get("section_completeness", 0) for s in filled) / max(len(filled), 1)
    )

    return {
        "document_type":        template.get("document_type", ""),
        "overall_completeness": round(overall, 3),
        "sections":             filled,
        "metadata": {
            "source_files":     filenames,
            "template_version": template.get("version", "1.0"),
        },
    }
