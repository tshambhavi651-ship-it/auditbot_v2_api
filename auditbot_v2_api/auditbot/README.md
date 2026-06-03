# AuditBot v2 — Modular Flask + Groq Architecture

## What Changed (v1 → v2)

| Area | v1 (Old) | v2 (New) |
|------|----------|----------|
| AI Engine | Anthropic Claude API | **Groq API** (llama-3.3-70b) |
| Architecture | Monolithic `master_runner.py` | **Flask app with Blueprints** |
| Execution | CLI / file watcher | **HTTP REST API + Dashboard** |
| Script trigger | Drop file in Downloads | **POST /api/audit/run** |
| Status tracking | Print to terminal | **Job tracker + polling** |

---

## Folder Structure

```
C:\AuditBot\
│
├── run.py                    ← Flask entry point — run this
├── config.py                 ← All settings (reads from .env)
├── requirements.txt          ← Dependencies
├── .env                      ← Your API keys (never commit)
│
├── app/
│   ├── __init__.py           ← Flask app factory (create_app)
│   │
│   ├── routes/
│   │   ├── audit.py          ← POST /api/audit/run  (full pipeline)
│   │   │                        POST /api/audit/generate  (script only)
│   │   │                        POST /api/audit/execute   (run saved script)
│   │   ├── controls.py       ← CRUD for saved control profiles
│   │   ├── reports.py        ← List / download Excel + PDF reports
│   │   ├── status.py         ← Job status polling
│   │   └── ui.py             ← Serves the web dashboard at /
│   │
│   ├── services/
│   │   ├── groq_caller.py    ← Groq API — generates Python audit scripts
│   │   ├── prompt_builder.py ← Builds structured prompts from control inputs
│   │   ├── script_runner.py  ← Validates, saves, and executes scripts
│   │   ├── report_service.py ← Excel + PDF + TOD/TOE generation
│   │   └── screenshot_service.py ← Silent evidence screenshots
│   │
│   └── utils/
│       └── job_tracker.py    ← Thread-safe in-memory job state
│
├── templates/
│   └── dashboard.html        ← Single-page web UI
│
└── core/                     ← Unchanged from v1 (copy here)
    ├── cloud_auth.py
    ├── resource_discovery.py
    ├── script_validator.py
    ├── report_generator.py
    ├── screenshot_capture.py
    └── tod_toe_generator.py
```

---

## Setup (5 steps)

### 1. Install dependencies
```bash
cd C:\AuditBot
pip install -r requirements.txt
```

### 2. Configure .env
```bash
copy .env.example .env
# Edit .env — add your GROQ_API_KEY from console.groq.com
```

### 3. Cloud authentication (same as v1)
```bash
az login                                  # Azure
aws configure                             # AWS
gcloud auth application-default login    # GCP
```

### 4. Copy v1 core files
```
Copy these from your v1 AuditBot folder into C:\AuditBot\core\:
    report_generator.py
    screenshot_capture.py
    tod_toe_generator.py
    cloud_auth.py
    resource_discovery.py
    script_validator.py
```

### 5. Run the server
```bash
python run.py
```
Open browser at **http://localhost:5050**

---

## API Reference

### Run Full Pipeline
```
POST /api/audit/run
{
  "framework":      "SOC2",
  "cloud_provider": "Azure",
  "control_id":     "CC6.1",
  "domain":         "Encryption",
  "description":    "Key Vault keys must have rotation policy enabled.",
  "service_type":   "Key Vault",          // optional
  "extra_context":  "Focus on prod vaults", // optional
  "take_screenshots": true               // optional, default true
}
→ 202 { "job_id": "a3f7b2c1", "status": "started" }
```

### Poll Job Status
```
GET /api/status/a3f7b2c1
→ { "job_id": "a3f7b2c1", "status": "running", "stage": "calling_groq", ... }
```

### Generate Script Only (no execution)
```
POST /api/audit/generate
(same body as /run)
→ 200 { "script": "import sys...", "model": "llama-3.3-70b-versatile" }
```

### List / Download Reports
```
GET  /api/reports
GET  /api/reports/download/<filename>
```

### Saved Controls (CRUD)
```
GET    /api/controls
POST   /api/controls
DELETE /api/controls/<id>
```

### Batch Run
```
POST /api/controls/batch
{ "control_ids": ["uuid1", "uuid2"] }
→ { "jobs": [{ "job_id": "...", "control_uuid": "..." }, ...] }
```

---

## Pipeline Stages

```
queued → building_prompt → calling_groq → script_generated →
running_script → script_complete → capturing_screenshots →
generating_report → done
```

---

## Groq Models

| Model | Speed | Context | Best for |
|-------|-------|---------|----------|
| `llama-3.3-70b-versatile` | Fast | 128k | Code generation (default) |
| `llama-3.1-8b-instant` | Very fast | 128k | Quick generation, lower cost |
| `mixtral-8x7b-32768` | Fast | 32k | Complex reasoning |

Change model in `.env`: `GROQ_MODEL=llama-3.1-8b-instant`

---

## Security Notes
- Zero hardcoded credentials — all cloud auth via CLI sessions
- `.env` file keeps API keys out of source code
- All evidence stays local — nothing sent externally except to Groq + cloud APIs
- Script validator auto-fixes generated scripts before execution
