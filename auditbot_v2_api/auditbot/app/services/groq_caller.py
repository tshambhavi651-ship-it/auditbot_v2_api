"""
app/services/groq_caller.py — Groq API Service
Replaces claude_caller.py. Uses Groq's OpenAI-compatible chat API.

Groq models available (2025):
    llama-3.3-70b-versatile   ← default, best for code generation
    llama-3.1-8b-instant      ← fastest, lower cost
    mixtral-8x7b-32768        ← 32k context window
    gemma2-9b-it              ← lightweight
"""

import re
import os
import logging
import datetime
from config import GROQ_API_KEY, GROQ_MODEL, SCRIPTS_FOLDER

log = logging.getLogger(__name__)

# System prompt used for every audit script generation call
SYSTEM_PROMPT = """You are AuditBot, an expert cloud security auditor and Python developer.
Your job is to generate production-ready Python audit scripts for cloud compliance evidence collection.

Rules for every script you generate:
1. Use only the cloud SDK already authenticated via CLI (az login / aws configure / gcloud auth).
2. NEVER hardcode credentials, passwords, subscription IDs, or API keys.
3. Auto-discover all resources — never ask for manual input.
4. Import cloud SDK clients inside try/except to handle missing packages gracefully.
5. Use resource_discovery.py functions if available (sys.path.insert to C:\\AuditBot).
6. Generate an evidence list of dicts, then call generate_both_reports() from report_generator.
7. All output paths use r'C:\\AuditBot\\output'.
8. No emojis in print statements. Use [OK], [FAIL], [WARN] prefixes.
9. No argparse. The script must run standalone with zero arguments.
10. End the script with: if __name__ == '__main__': main()

Respond with ONLY a Python code block — no explanation, no preamble."""


def generate_audit_script(prompt: str) -> tuple[str, str]:
    """
    Call Groq API with the given prompt.
    Returns (script_text: str, model_used: str).
    Raises RuntimeError on failure.
    """
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is not set. Add it to your .env file.")

    try:
        from groq import Groq
    except ImportError:
        raise RuntimeError("groq package not installed. Run: pip install groq")

    log.info("Calling Groq API (model=%s, prompt_len=%d)", GROQ_MODEL, len(prompt))

    client = Groq(api_key=GROQ_API_KEY)

    response = client.chat.completions.create(
        model    = GROQ_MODEL,
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user",   "content": prompt},
        ],
        temperature = 0.15,     # lower = more deterministic code
        max_tokens  = 8192,
    )

    raw_text   = response.choices[0].message.content
    model_used = response.model

    log.info("Groq responded: %d chars, model=%s", len(raw_text), model_used)

    script = _extract_python(raw_text)
    return script, model_used


def _extract_python(text: str) -> str:
    """Pull the largest ```python ... ``` block, or return full text."""
    matches = re.findall(r"```python(.*?)```", text, re.DOTALL)
    if matches:
        return max(matches, key=len).strip()
    # Fallback: strip any lone ``` fences
    clean = re.sub(r"```\w*", "", text).strip()
    return clean


def save_script(script_text: str, prefix: str = "audit_script") -> str:
    """Save script to SCRIPTS_FOLDER with timestamp. Returns full path."""
    os.makedirs(SCRIPTS_FOLDER, exist_ok=True)
    ts       = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{prefix}_{ts}.py"
    path     = os.path.join(SCRIPTS_FOLDER, filename)
    with open(path, "w", encoding="utf-8") as f:
        f.write(script_text)
    log.info("Script saved: %s", path)
    return path
