# ============================================================
# config.py — AuditBot Universal Config
# Credentials loaded from .env automatically.
# NO Azure/AWS/GCP credentials hardcoded here.
# ============================================================

import os
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

# --- Groq API ---
GROQ_API_KEY   = os.getenv("GROQ_API_KEY")
GROQ_MODEL     = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

# --- (Legacy) Claude API key kept for backward compat ---
CLAUDE_API_KEY = os.getenv("CLAUDE_API_KEY")
CLAUDE_MODEL   = os.getenv("CLAUDE_MODEL", "claude-opus-4-6")

# --- Flask ---
SECRET_KEY     = os.getenv("SECRET_KEY", "change-me-in-production")

# --- Folders ---
BASE_DIR        = r"C:\AuditBot"
SCRIPTS_FOLDER  = os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Downloads")
OUTPUT_FOLDER   = os.path.join(BASE_DIR, "output")
LOGS_FOLDER     = os.path.join(BASE_DIR, "logs")
SCRIPTS_DIR     = SCRIPTS_FOLDER
LOGS_DIR        = LOGS_FOLDER
SCREENSHOTS_DIR = os.path.join(OUTPUT_FOLDER, "screenshots")
PROMPT_DOCX_PATH = os.path.join(BASE_DIR, "prompt", "audit_prompt.docx")

# --- Report Settings ---
REPORT_TITLE      = "Cloud Audit Evidence Report"
AUDITOR_NAME      = os.getenv("AUDITOR_NAME", "Your Name")
ORGANIZATION_NAME = os.getenv("ORGANIZATION_NAME", "Your Organization")

# --- Notifications ---
ENABLE_NOTIFICATIONS = True

# --- Atlassian / Jira ---
ATLASSIAN_EMAIL     = os.getenv("ATLASSIAN_EMAIL")
ATLASSIAN_API_TOKEN = os.getenv("ATLASSIAN_API_TOKEN")
ATLASSIAN_DOMAIN    = os.getenv("ATLASSIAN_DOMAIN")

# --- Supported Frameworks ---
SUPPORTED_FRAMEWORKS = ["SOC2", "ISO27001", "NIST CSF", "PCI-DSS", "CIS", "HIPAA", "FedRAMP"]
SUPPORTED_CLOUDS     = ["Azure", "AWS", "GCP"]

# ============================================================
# NO CLOUD CREDENTIALS HERE.
# Azure → az login / Managed Identity
# AWS   → aws configure / IAM Role / SSO
# GCP   → gcloud auth application-default login
# ============================================================
