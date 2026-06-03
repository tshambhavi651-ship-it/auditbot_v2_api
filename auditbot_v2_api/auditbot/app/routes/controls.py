"""
app/routes/controls.py — Audit Controls Management

GET  /api/controls              → list all saved control profiles
POST /api/controls              → save a new control profile
GET  /api/controls/<id>         → fetch single control profile
DELETE /api/controls/<id>       → remove a control profile
GET  /api/controls/frameworks   → list supported frameworks
GET  /api/controls/clouds       → list supported cloud providers
"""

import os
import json
import uuid
import logging
from datetime import datetime, timezone
from flask import Blueprint, request, jsonify
from config import LOGS_FOLDER, SUPPORTED_FRAMEWORKS, SUPPORTED_CLOUDS

controls_bp = Blueprint("controls", __name__)
log = logging.getLogger(__name__)

# ── Simple JSON file-based store (swap for SQLite/DB later) ────────────────
STORE_PATH = os.path.join(LOGS_FOLDER, "controls_store.json")


def _load_store() -> dict:
    if os.path.isfile(STORE_PATH):
        try:
            with open(STORE_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def _save_store(data: dict):
    os.makedirs(LOGS_FOLDER, exist_ok=True)
    with open(STORE_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


# ── Routes ──────────────────────────────────────────────────────────────────

@controls_bp.route("", methods=["GET"])
def list_controls():
    """Return all saved control profiles sorted by created_at desc."""
    store  = _load_store()
    items  = list(store.values())
    items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return jsonify({"controls": items, "count": len(items)})


@controls_bp.route("", methods=["POST"])
def create_control():
    """
    Save a new audit control profile.

    Required: framework, cloud_provider, control_id, domain, description
    Optional: service_type, extra_context, tags
    """
    data = request.get_json(silent=True) or {}
    required = ["framework", "cloud_provider", "control_id", "domain", "description"]
    missing  = [f for f in required if not data.get(f, "").strip()]
    if missing:
        return jsonify({"error": f"Missing: {', '.join(missing)}"}), 400

    if data["cloud_provider"] not in SUPPORTED_CLOUDS:
        return jsonify({"error": f"cloud_provider must be one of: {SUPPORTED_CLOUDS}"}), 400

    control_id = str(uuid.uuid4())
    record = {
        "id"            : control_id,
        "framework"     : data["framework"].strip(),
        "cloud_provider": data["cloud_provider"].strip(),
        "control_id"    : data["control_id"].strip(),
        "domain"        : data["domain"].strip(),
        "description"   : data["description"].strip(),
        "service_type"  : data.get("service_type", "").strip(),
        "extra_context" : data.get("extra_context", "").strip(),
        "tags"          : data.get("tags", []),
        "created_at"    : datetime.now(timezone.utc).isoformat(),
    }

    store = _load_store()
    store[control_id] = record
    _save_store(store)

    log.info("Control created: %s / %s", record["control_id"], record["framework"])
    return jsonify({"control": record}), 201


@controls_bp.route("/<string:control_uuid>", methods=["GET"])
def get_control(control_uuid: str):
    store = _load_store()
    record = store.get(control_uuid)
    if not record:
        return jsonify({"error": "Control not found"}), 404
    return jsonify({"control": record})


@controls_bp.route("/<string:control_uuid>", methods=["DELETE"])
def delete_control(control_uuid: str):
    store = _load_store()
    if control_uuid not in store:
        return jsonify({"error": "Control not found"}), 404
    deleted = store.pop(control_uuid)
    _save_store(store)
    return jsonify({"deleted": deleted["control_id"], "id": control_uuid})


@controls_bp.route("/frameworks", methods=["GET"])
def list_frameworks():
    return jsonify({"frameworks": SUPPORTED_FRAMEWORKS})


@controls_bp.route("/clouds", methods=["GET"])
def list_clouds():
    return jsonify({"clouds": SUPPORTED_CLOUDS})


@controls_bp.route("/batch", methods=["POST"])
def batch_run():
    """
    Queue multiple controls for sequential execution.

    Request JSON: { "control_ids": ["uuid1", "uuid2", ...] }
    Returns a list of job_ids in the same order.
    """
    import threading
    from app.services.groq_caller    import generate_audit_script
    from app.services.prompt_builder import build_prompt
    from app.services.script_runner  import save_and_run_script
    from app.services.report_service import compile_report
    from app.utils.job_tracker       import job_tracker

    data = request.get_json(silent=True) or {}
    ids  = data.get("control_ids", [])
    if not ids:
        return jsonify({"error": "control_ids list is required"}), 400

    store = _load_store()
    jobs  = []

    for uuid_str in ids:
        record = store.get(uuid_str)
        if not record:
            jobs.append({"control_uuid": uuid_str, "error": "not found"})
            continue

        job_id = job_tracker.create(payload=record)
        jobs.append({"control_uuid": uuid_str, "job_id": job_id})

        def _run(jid=job_id, rec=record):
            try:
                job_tracker.update(jid, "building_prompt")
                prompt = build_prompt(**{k: rec.get(k, "") for k in
                    ["framework","cloud_provider","control_id","domain","description","extra_context"]})
                job_tracker.update(jid, "calling_groq")
                script_text, model = generate_audit_script(prompt)
                job_tracker.update(jid, "running_script")
                result = save_and_run_script(script_text=script_text,
                                             control_id=rec["control_id"],
                                             cloud_provider=rec["cloud_provider"])
                if result["success"]:
                    compile_report(evidence=result.get("evidence", []),
                                   control_name=f"{rec['control_id']} — {rec['domain']}",
                                   cloud_provider=rec["cloud_provider"],
                                   framework=rec["framework"],
                                   control_id=rec["control_id"],
                                   service_type=rec.get("service_type", rec["domain"]))
                    job_tracker.finish(jid, {"records": len(result.get("evidence", []))})
                else:
                    job_tracker.fail(jid, result["error"])
            except Exception as exc:
                job_tracker.fail(jid, str(exc))

        threading.Thread(target=_run, daemon=True, name=f"batch-{job_id}").start()

    return jsonify({"jobs": jobs}), 202
