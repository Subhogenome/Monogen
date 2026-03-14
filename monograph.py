"""
core/template.py
----------------
All template operations: extract from docs, generate from description, refine.

A template is a plain dict that looks like:
{
  "document_type": "Regulatory Drug Monograph",
  "description":   "...",
  "version":       "1.0",
  "sections": [
    {
      "section_name":    "Executive Summary",
      "purpose":         "...",
      "mandatory":       true,
      "expected_length": "medium",
      "writing_style":   "regulatory",
      "tone":            "formal",
      "evidence_policy": "citation_required",
      "coverage_ratio":  1.0,
      "fields": [
        {
          "key":         "product_name",
          "label":       "Product Name",
          "description": "Full proprietary and generic name of the product",
          "data_type":   "string",
          "required":    true
        }
      ]
    }
  ]
}

Public API:
    async extract_from_docs(file_paths, progress_cb)    -> dict
    async generate_from_description(description, progress_cb) -> dict
    async refine(template, instruction, progress_cb)    -> dict
    save_template(template, name)
    load_template(name)                                 -> dict
    list_saved()                                        -> list[str]
    delete_template(name)
"""

import json
import os
import logging

from config    import TEMPLATE_DIR
from utils.llm import chat_json
from utils.file_reader import read_uploaded_file

log = logging.getLogger(__name__)

# ── Schema used in every LLM prompt ──────────────────────────────────────────

_SECTION_SCHEMA = {
    "section_name":    "string",
    "purpose":         "string",
    "mandatory":       True,
    "expected_length": "short|medium|long",
    "writing_style":   "scientific|regulatory|clinical|technical|general",
    "tone":            "formal|neutral|descriptive",
    "evidence_policy": "citation_required|preferred|optional",
    "coverage_ratio":  1.0,
    "fields": [
        {
            "key":         "field_key_snake_case",
            "label":       "Human-Readable Label",
            "description": "What exactly to extract for this field",
            "data_type":   "string|list|boolean|object|number",
            "required":    True,
        }
    ],
}

_TEMPLATE_SCHEMA = {
    "document_type": "string",
    "description":   "string",
    "version":       "1.0",
    "sections":      [_SECTION_SCHEMA],
}

_SYSTEM = (
    "You are a document structure expert with deep knowledge of regulatory, "
    "clinical, and scientific documentation standards. "
    "Return ONLY valid JSON — no markdown, no commentary."
)


# ── Template generation ───────────────────────────────────────────────────────

async def extract_from_docs(
    uploaded_files: list,
    progress_cb=None,
) -> dict:
    """
    Analyze example documents and infer a reusable template structure.

    Args:
        uploaded_files: list of Streamlit UploadedFile objects
        progress_cb:    optional callable(message: str) for status updates

    Returns:
        Template dict.
    """
    excerpts = []
    for uf in uploaded_files:
        content = read_uploaded_file(uf)
        excerpts.append(f"=== {uf.name} ===\n{content[:6_000]}")
        if progress_cb:
            progress_cb(f"Extracted: {uf.name}")

    combined = "\n\n".join(excerpts)
    if progress_cb:
        progress_cb("Analyzing document structure…")

    result = chat_json(
        f"Analyze the following example documents and infer a comprehensive, "
        f"reusable template that captures their structure, sections, and fields.\n\n"
        f"Return a STRICT JSON matching this schema:\n"
        f"{json.dumps(_TEMPLATE_SCHEMA, indent=2)}\n\n"
        f"Documents:\n{combined[:12_000]}",
        system=_SYSTEM,
        max_tokens=4096,
    )

    if progress_cb:
        progress_cb("Template extracted ✅")

    return result if isinstance(result, dict) else {}


async def generate_from_description(
    description: str,
    progress_cb=None,
) -> dict:
    """
    Generate a template purely from a plain-language description of the document type.

    Args:
        description: e.g. "Regulatory drug monograph for NDA submission"
        progress_cb: optional callable(message: str)

    Returns:
        Template dict.
    """
    if progress_cb:
        progress_cb("Reasoning about document structure…")

    result = chat_json(
        f"You are designing a document template for the following document type:\n"
        f"\"{description}\"\n\n"
        f"Think carefully about:\n"
        f"- What sections does this document type typically contain?\n"
        f"- What specific data fields are expected in each section?\n"
        f"- What writing style, tone, and evidence requirements apply?\n"
        f"- Which sections and fields are mandatory vs optional?\n\n"
        f"Return a STRICT JSON matching this schema:\n"
        f"{json.dumps(_TEMPLATE_SCHEMA, indent=2)}",
        system=_SYSTEM,
        max_tokens=4096,
    )

    if progress_cb:
        progress_cb("Template generated ✅")

    return result if isinstance(result, dict) else {}


async def refine(
    template: dict,
    instruction: str,
    progress_cb=None,
) -> dict:
    """
    Refine an existing template based on a plain-language instruction.
    The full template is included so the LLM can modify specific sections/fields.

    Args:
        template:    existing template dict
        instruction: e.g. "Add a pharmacokinetics section with ADME fields"
        progress_cb: optional callable(message: str)

    Returns:
        Updated template dict (falls back to original on failure).
    """
    if progress_cb:
        progress_cb("Applying refinement…")

    result = chat_json(
        f"Refine the template below according to this instruction:\n"
        f"\"{instruction}\"\n\n"
        f"Rules:\n"
        f"- Keep all existing sections and fields unless the instruction says to remove them.\n"
        f"- Add, modify, or reorganize as instructed.\n"
        f"- Return the COMPLETE updated template as valid JSON (same schema as input).\n\n"
        f"Current template:\n{json.dumps(template, indent=2)}",
        system=_SYSTEM,
        max_tokens=4096,
    )

    if progress_cb:
        progress_cb("Refinement applied ✅")

    return result if isinstance(result, dict) else template


# ── Template persistence ──────────────────────────────────────────────────────

def save_template(template: dict, name: str) -> str:
    """
    Save a template dict to TEMPLATE_DIR/<name>.json.
    Returns the saved file path.
    """
    path = os.path.join(TEMPLATE_DIR, f"{name}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(template, f, indent=2, ensure_ascii=False)
    log.info("Template saved: %s", path)
    return path


def load_template(name: str) -> dict:
    """Load a saved template by name (with or without .json extension)."""
    if not name.endswith(".json"):
        name = name + ".json"
    path = os.path.join(TEMPLATE_DIR, name)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def list_saved() -> list[str]:
    """Return sorted list of saved template filenames."""
    return sorted(f for f in os.listdir(TEMPLATE_DIR) if f.endswith(".json"))


def delete_template(name: str) -> None:
    """Delete a saved template file."""
    if not name.endswith(".json"):
        name = name + ".json"
    path = os.path.join(TEMPLATE_DIR, name)
    if os.path.exists(path):
        os.remove(path)
        log.info("Template deleted: %s", path)
