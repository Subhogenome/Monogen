"""
config.py
---------
Single source of truth for all environment variables and constants.
Every other module imports from here — no bare os.environ calls elsewhere.
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ── Groq ──────────────────────────────────────────────────────────────────────
GROQ_API_KEY    = os.environ.get("GROQ_API_KEY", "")
GROQ_CHAT_MODEL = os.environ.get("GROQ_CHAT_MODEL", "llama-3.3-70b-versatile")

# ── Storage ───────────────────────────────────────────────────────────────────
TEMPLATE_DIR = os.path.abspath("saved_templates")

# ── Pipeline ──────────────────────────────────────────────────────────────────
LLM_RETRIES         = 4
MAX_CONTENT_CHARS   = 8_000    # chars of a single file sent to LLM per section fill
MAX_SECTION_WORKERS = 6        # parallel section-fill workers

# Supported upload types
SUPPORTED_EXTENSIONS = ["pdf", "docx", "txt", "md", "csv", "xlsx"]

os.makedirs(TEMPLATE_DIR, exist_ok=True)
