# MonoGen — Automated Monograph Generation

Two-stage LLM pipeline: build a document **template**, then **fill it** from source documents.

---

## What it does

### Template Builder
| Source | How |
|---|---|
| Upload example documents | LLM infers sections, fields, metadata from their structure |
| Plain-language description | LLM reasons about what the document type needs |
| Refinement prompt | LLM updates the template to add, remove, or adjust anything |

### Monograph Builder
1. Choose a saved template, upload one, or generate on-the-fly
2. Optionally refine the template before running
3. Upload your source documents (any supported format)
4. Each section is filled in **parallel** — LLM extracts exactly the fields defined
5. Every field gets a status (`found` / `partial` / `not_found`), confidence score, and note
6. Export as **JSON** or **DOCX**

---

## Project structure

```
monogen/
├── app.py                    ← Streamlit UI (entry point, UI only)
├── config.py                 ← all env vars & constants
│
├── core/
│   ├── __init__.py
│   ├── template.py           ← extract / generate / refine templates + persistence
│   ├── monograph.py          ← fill template sections in parallel from source docs
│   └── exporter.py           ← serialize monograph to JSON bytes or DOCX bytes
│
├── utils/
│   ├── __init__.py
│   ├── llm.py                ← Groq client (chat, chat_json, extract_json)
│   ├── file_reader.py        ← extract text from PDF / DOCX / XLSX / CSV / TXT
│   └── async_runner.py       ← safe asyncio helper for Streamlit
│
└── saved_templates/          ← persisted template JSON files (git-ignored)
```

**Dependency rule:** `app.py` → `core/` → `utils/`  
Nothing imports upward. `core/` modules are independently testable.

---

## Setup

```bash
cd monogen

python -m venv .venv
source .venv/bin/activate     # Windows: .venv\Scripts\activate

pip install -r requirements.txt

cp .env.example .env
# Add your GROQ_API_KEY

streamlit run app.py
```

---

## Environment variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `GROQ_API_KEY` | ✅ | — | [console.groq.com](https://console.groq.com) |
| `GROQ_CHAT_MODEL` | ❌ | `llama-3.3-70b-versatile` | Any Groq chat model |

---

## Supported source document formats

| Format | Library |
|---|---|
| PDF | pdfplumber |
| DOCX | python-docx |
| XLSX | pandas + openpyxl |
| CSV | pandas |
| TXT / MD | UTF-8 decode |

---

## Template schema

```json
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
          "description": "Full proprietary and generic name",
          "data_type":   "string",
          "required":    true
        }
      ]
    }
  ]
}
```

---

## Monograph output schema

```json
{
  "document_type":        "...",
  "overall_completeness": 0.82,
  "sections": [
    {
      "section_name":         "Executive Summary",
      "section_completeness": 0.90,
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
    "source_files":    ["clinical_report.pdf"],
    "template_version": "1.0"
  }
}
```
