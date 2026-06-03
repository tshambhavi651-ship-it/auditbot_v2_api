"""
app/routes/audit.py — Core Audit Pipeline Routes

POST /api/audit/run       → full pipeline: prompt → script → run → screenshot → Excel
POST /api/audit/generate  → prompt → script only (no execution)
POST /api/audit/execute   → execute an already-saved script by filename
"""

import os
import threading
import logging
from flask import Blueprint, request, jsonify

from app.services.groq_caller      import generate_audit_script
from app.services.prompt_builder   import build_prompt
from app.services.script_runner    import save_and_run_script
from app.services.report_service   import compile_report
from app.services.screenshot_service import take_screenshots
from app.utils.job_tracker         import job_tracker

audit_bp = Blueprint("audit", __name__)
log = logging.getLogger(__name__)


# ── Helpers ────────────────────────────────────────────────────────────────

def _validate_run_payload(data: dict) -> str | None:
    """Return error string if required fields are missing, else None."""
    required = ["framework", "cloud_provider", "control_id", "domain", "description"]
    missing  = [f for f in required if not data.get(f, "").strip()]
    if missing:
        return f"Missing required fields: {', '.join(missing)}"
    if data["cloud_provider"] not in ("Azure", "AWS", "GCP"):
        return "cloud_provider must be one of: Azure, AWS, GCP"
    return None


def _pipeline(job_id: str, payload: dict, run_script: bool, take_shots: bool):
    """
    Background thread: build prompt → call Groq → save script →
    optionally run → optionally screenshot → generate Excel.
    Updates job_tracker at each stage.
    """
    try:
        job_tracker.update(job_id, "building_prompt")

        # 1. Build structured prompt
        prompt = build_prompt(
            framework      = payload["framework"],
            cloud_provider = payload["cloud_provider"],
            control_id     = payload["control_id"],
            domain         = payload["domain"],
            description    = payload["description"],
            extra_context  = payload.get("extra_context", ""),
        )
        job_tracker.update(job_id, "calling_groq")

        # 2. Call Groq → Python script text
        script_text, model_used = generate_audit_script(prompt)
        job_tracker.update(job_id, "script_generated", {"model": model_used})

        if not run_script:
            job_tracker.finish(job_id, {"script": script_text, "model": model_used})
            return

        # 3. Save + validate + run script
        job_tracker.update(job_id, "running_script")
        result = save_and_run_script(
            script_text    = script_text,
            control_id     = payload["control_id"],
            cloud_provider = payload["cloud_provider"],
        )
        if not result["success"]:
            job_tracker.fail(job_id, result["error"])
            return

        evidence       = result.get("evidence", [])
        script_path    = result["script_path"]
        job_tracker.update(job_id, "script_complete", {"records": len(evidence)})

        # 4. Screenshots (optional)
        screenshot_paths = []
        if take_shots and evidence:
            job_tracker.update(job_id, "capturing_screenshots")
            screenshot_paths = take_screenshots(
                evidence       = evidence,
                cloud_provider = payload["cloud_provider"],
                service_type   = payload.get("service_type", payload["domain"]),
                framework      = payload["framework"],
                control_id     = payload["control_id"],
            )

        # 5. Generate Excel + PDF
        job_tracker.update(job_id, "generating_report")
        report_paths = compile_report(
            evidence         = evidence,
            control_name     = f"{payload['control_id']} — {payload['domain']}",
            cloud_provider   = payload["cloud_provider"],
            framework        = payload["framework"],
            control_id       = payload["control_id"],
            service_type     = payload.get("service_type", payload["domain"]),
            screenshot_paths = screenshot_paths,
        )

        job_tracker.finish(job_id, {
            "script_path"      : script_path,
            "evidence_records" : len(evidence),
            "screenshot_count" : len(screenshot_paths),
            "excel_path"       : report_paths.get("excel", ""),
            "pdf_path"         : report_paths.get("pdf", ""),
        })

    except Exception as exc:
        log.exception("Pipeline error for job %s", job_id)
        job_tracker.fail(job_id, str(exc))


# ── Routes ──────────────────────────────────────────────────────────────────

@audit_bp.route("/run", methods=["POST"])
def run_full_pipeline():
    """
    Full pipeline: input controls → Groq generates script → execute →
    screenshot → Excel report.

    Request JSON:
        framework, cloud_provider, control_id, domain, description
        [optional] extra_context, service_type, take_screenshots (bool)
    """
    data  = request.get_json(silent=True) or {}
    error = _validate_run_payload(data)
    if error:
        return jsonify({"error": error}), 400

    job_id = job_tracker.create(payload=data)
    take_shots = bool(data.get("take_screenshots", True))

    thread = threading.Thread(
        target   = _pipeline,
        args     = (job_id, data, True, take_shots),
        daemon   = True,
        name     = f"audit-{job_id}",
    )
    thread.start()

    return jsonify({
        "job_id"  : job_id,
        "status"  : "started",
        "message" : "Pipeline running. Poll /api/status/<job_id> for updates.",
    }), 202


@audit_bp.route("/generate", methods=["POST"])
def generate_script_only():
    """
    Generate a Python audit script from control inputs using Groq.
    Does NOT execute the script.

    Returns the script text immediately (synchronous).
    """
    data  = request.get_json(silent=True) or {}
    error = _validate_run_payload(data)
    if error:
        return jsonify({"error": error}), 400

    try:
        prompt = build_prompt(
            framework      = data["framework"],
            cloud_provider = data["cloud_provider"],
            control_id     = data["control_id"],
            domain         = data["domain"],
            description    = data["description"],
            extra_context  = data.get("extra_context", ""),
        )
        script_text, model_used = generate_audit_script(prompt)
        return jsonify({
            "script" : script_text,
            "model"  : model_used,
            "prompt_length": len(prompt),
        })
    except Exception as exc:
        log.exception("Script generation failed")
        return jsonify({"error": str(exc)}), 500


@audit_bp.route("/execute", methods=["POST"])
def execute_saved_script():
    """
    Execute a previously saved script by filename.

    Request JSON: { "script_filename": "audit_script_20250101_120000.py" }
    """
    data     = request.get_json(silent=True) or {}
    filename = data.get("script_filename", "").strip()
    if not filename:
        return jsonify({"error": "script_filename is required"}), 400

    from config import SCRIPTS_FOLDER
    script_path = os.path.join(SCRIPTS_FOLDER, filename)
    if not os.path.isfile(script_path):
        return jsonify({"error": f"Script not found: {filename}"}), 404

    job_id = job_tracker.create(payload={"script_filename": filename})

    def _run():
        try:
            job_tracker.update(job_id, "running_script")
            result = save_and_run_script(script_path=script_path)
            if result["success"]:
                job_tracker.finish(job_id, {"records": len(result.get("evidence", []))})
            else:
                job_tracker.fail(job_id, result["error"])
        except Exception as exc:
            job_tracker.fail(job_id, str(exc))

    threading.Thread(target=_run, daemon=True, name=f"exec-{job_id}").start()
    return jsonify({"job_id": job_id, "status": "started"}), 202
