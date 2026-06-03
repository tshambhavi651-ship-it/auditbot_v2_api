"""
routes.py — AuditBot API
========================
All routes in one file, registered as a single Blueprint.
JWT is required on every route except  POST /api/auth/login.

Roles
-----
admin   → full access
auditor → pipeline, controls, reports  (no user management)
viewer  → GET only on controls and reports

Mount in app factory:
    from routes import api
    app.register_blueprint(api, url_prefix="/api")
"""

import os
import threading
import logging

from flask import Blueprint, request, jsonify
from flask_jwt_extended import (
    create_access_token, create_refresh_token,
    jwt_required, get_jwt_identity, get_jwt,
)

from app.services.groq_caller    import generate_audit_script
from app.services.prompt_builder import build_prompt
from app.services.script_runner  import save_and_run_script
from app.services.report_service import compile_report
from app.services.screenshot_service import take_screenshots
from app.utils.job_tracker       import job_tracker
from app.utils.user_store        import verify_password, list_users, create_user, deactivate_user, change_password
from app.utils.auth              import require_auth, require_role, revoke_token

api = Blueprint("api", __name__)
log = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════
# AUTH ROUTES   /api/auth/*
# ═══════════════════════════════════════════════════════════════════

@api.route("/auth/login", methods=["POST"])
def login():
    """
    POST /api/auth/login
    ─────────────────────
    Body  : { "username": "auditor", "password": "audit123" }
    200   : { "access_token", "refresh_token", "user": {id, username, role} }
    401   : { "error": "Invalid credentials" }
    """
    data     = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    password = data.get("password", "")

    user = verify_password(username, password)
    if not user:
        return jsonify({"error": "Invalid credentials"}), 401

    additional_claims = {"role": user["role"]}
    access_token  = create_access_token(identity=user["id"],
                                        additional_claims=additional_claims)
    refresh_token = create_refresh_token(identity=user["id"],
                                         additional_claims=additional_claims)
    return jsonify({
        "access_token" : access_token,
        "refresh_token": refresh_token,
        "user"         : user,
    })


@api.route("/auth/refresh", methods=["POST"])
@jwt_required(refresh=True)
def refresh():
    """
    POST /api/auth/refresh
    ──────────────────────
    Header : Authorization: Bearer <refresh_token>
    200    : { "access_token" }
    """
    identity = get_jwt_identity()
    claims   = get_jwt()
    new_token = create_access_token(
        identity=identity,
        additional_claims={"role": claims.get("role", "viewer")}
    )
    return jsonify({"access_token": new_token})


@api.route("/auth/logout", methods=["POST"])
@jwt_required()
def logout():
    """
    POST /api/auth/logout
    ─────────────────────
    Revokes the current access token (adds jti to blocklist).
    Header : Authorization: Bearer <access_token>
    200    : { "message": "Logged out" }
    """
    jti = get_jwt()["jti"]
    revoke_token(jti)
    return jsonify({"message": "Logged out successfully"})


@api.route("/auth/me", methods=["GET"])
@jwt_required()
def me():
    """
    GET /api/auth/me
    ────────────────
    Returns the identity of the authenticated user.
    200 : { "id", "role" }
    """
    return jsonify({
        "id"  : get_jwt_identity(),
        "role": get_jwt().get("role", "viewer"),
    })


# ═══════════════════════════════════════════════════════════════════
# USER MANAGEMENT   /api/users/*   (admin only)
# ═══════════════════════════════════════════════════════════════════

@api.route("/users", methods=["GET"])
@require_role("admin")
def get_users():
    """
    GET /api/users
    ──────────────
    Role  : admin
    200   : { "users": [ {id, username, role, active}, ... ] }
    """
    return jsonify({"users": list_users()})


@api.route("/users", methods=["POST"])
@require_role("admin")
def add_user():
    """
    POST /api/users
    ───────────────
    Role  : admin
    Body  : { "username", "password", "role": "admin|auditor|viewer" }
    201   : { "user": {id, username, role} }
    400   : { "error": "..." }
    """
    data = request.get_json(silent=True) or {}
    user, err = create_user(
        data.get("username", ""),
        data.get("password", ""),
        data.get("role", "viewer"),
    )
    if err:
        return jsonify({"error": err}), 400
    return jsonify({"user": user}), 201


@api.route("/users/<string:username>", methods=["DELETE"])
@require_role("admin")
def remove_user(username):
    """
    DELETE /api/users/<username>
    ─────────────────────────────
    Role  : admin
    200   : { "message": "User deactivated" }
    404   : { "error": "User not found" }
    """
    if not deactivate_user(username):
        return jsonify({"error": "User not found"}), 404
    return jsonify({"message": f"User '{username}' deactivated"})


@api.route("/users/<string:username>/password", methods=["PATCH"])
@require_role("admin")
def update_password(username):
    """
    PATCH /api/users/<username>/password
    ──────────────────────────────────────
    Role  : admin
    Body  : { "new_password": "..." }
    200   : { "message": "Password updated" }
    """
    data = request.get_json(silent=True) or {}
    new_pw = data.get("new_password", "")
    if len(new_pw) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 400
    if not change_password(username, new_pw):
        return jsonify({"error": "User not found"}), 404
    return jsonify({"message": "Password updated"})


# ═══════════════════════════════════════════════════════════════════
# CONTROLS   /api/controls/*   (auditor + admin write, viewer read)
# ═══════════════════════════════════════════════════════════════════

import uuid as _uuid, json as _json
from config import LOGS_FOLDER

_CONTROLS_PATH = os.path.join(LOGS_FOLDER, "controls_store.json")

def _load_controls():
    try:
        if os.path.isfile(_CONTROLS_PATH):
            with open(_CONTROLS_PATH, encoding="utf-8") as f:
                return _json.load(f)
    except Exception:
        pass
    return {}

def _save_controls(data):
    os.makedirs(LOGS_FOLDER, exist_ok=True)
    with open(_CONTROLS_PATH, "w", encoding="utf-8") as f:
        _json.dump(data, f, indent=2)


@api.route("/controls", methods=["GET"])
@jwt_required()
def list_controls():
    """
    GET /api/controls
    ──────────────────
    Role  : any authenticated user
    Query : ?framework=SOC2  &cloud=Azure  &domain=Encryption
    200   : { "controls": [...], "count": N }
    """
    fw     = request.args.get("framework", "").lower()
    cloud  = request.args.get("cloud", "").lower()
    domain = request.args.get("domain", "").lower()

    items = list(_load_controls().values())
    if fw:     items = [c for c in items if c.get("framework","").lower() == fw]
    if cloud:  items = [c for c in items if c.get("cloud_provider","").lower() == cloud]
    if domain: items = [c for c in items if c.get("domain","").lower() == domain]

    items.sort(key=lambda x: x.get("created_at",""), reverse=True)
    return jsonify({"controls": items, "count": len(items)})


@api.route("/controls/<string:cid>", methods=["GET"])
@jwt_required()
def get_control(cid):
    """
    GET /api/controls/<id>
    ───────────────────────
    200 : { "control": {...} }
    404 : { "error": "Not found" }
    """
    rec = _load_controls().get(cid)
    if not rec:
        return jsonify({"error": "Control not found"}), 404
    return jsonify({"control": rec})


@api.route("/controls", methods=["POST"])
@require_role("admin", "auditor")
def create_control():
    """
    POST /api/controls
    ───────────────────
    Role  : admin | auditor
    Body  : {
        "framework", "cloud_provider", "control_id",
        "domain", "description",
        "service_type"?  "extra_context"?  "tags"?: []
    }
    201   : { "control": {...} }
    400   : { "error": "Missing fields: ..." }
    """
    from datetime import datetime, timezone
    data = request.get_json(silent=True) or {}
    required = ["framework","cloud_provider","control_id","domain","description"]
    missing  = [f for f in required if not str(data.get(f,"")).strip()]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400
    if data["cloud_provider"] not in ("Azure","AWS","GCP"):
        return jsonify({"error": "cloud_provider must be Azure | AWS | GCP"}), 400

    cid = str(_uuid.uuid4())
    rec = {
        "id"            : cid,
        "framework"     : data["framework"].strip(),
        "cloud_provider": data["cloud_provider"].strip(),
        "control_id"    : data["control_id"].strip(),
        "domain"        : data["domain"].strip(),
        "description"   : data["description"].strip(),
        "service_type"  : data.get("service_type","").strip(),
        "extra_context" : data.get("extra_context","").strip(),
        "tags"          : data.get("tags",[]),
        "created_by"    : get_jwt_identity(),
        "created_at"    : datetime.now(timezone.utc).isoformat(),
    }
    store = _load_controls()
    store[cid] = rec
    _save_controls(store)
    return jsonify({"control": rec}), 201


@api.route("/controls/<string:cid>", methods=["PUT"])
@require_role("admin", "auditor")
def update_control(cid):
    """
    PUT /api/controls/<id>
    ───────────────────────
    Role  : admin | auditor
    Body  : any subset of control fields to update
    200   : { "control": {...} }
    404   : { "error": "Not found" }
    """
    store = _load_controls()
    if cid not in store:
        return jsonify({"error": "Control not found"}), 404
    data = request.get_json(silent=True) or {}
    allowed = ["framework","cloud_provider","control_id","domain",
               "description","service_type","extra_context","tags"]
    for k in allowed:
        if k in data:
            store[cid][k] = data[k]
    _save_controls(store)
    return jsonify({"control": store[cid]})


@api.route("/controls/<string:cid>", methods=["DELETE"])
@require_role("admin", "auditor")
def delete_control(cid):
    """
    DELETE /api/controls/<id>
    ──────────────────────────
    Role  : admin | auditor
    200   : { "deleted": "<control_id>" }
    404   : { "error": "Not found" }
    """
    store = _load_controls()
    if cid not in store:
        return jsonify({"error": "Control not found"}), 404
    deleted = store.pop(cid)
    _save_controls(store)
    return jsonify({"deleted": deleted["control_id"], "id": cid})


# ═══════════════════════════════════════════════════════════════════
# AUDIT PIPELINE   /api/audit/*   (auditor + admin)
# ═══════════════════════════════════════════════════════════════════

def _validate_run_body(data):
    required = ["framework","cloud_provider","control_id","domain","description"]
    missing  = [f for f in required if not str(data.get(f,"")).strip()]
    if missing: return f"Missing: {', '.join(missing)}"
    if data["cloud_provider"] not in ("Azure","AWS","GCP"):
        return "cloud_provider must be Azure | AWS | GCP"
    return None


def _run_pipeline(job_id, payload, run_script, take_shots):
    try:
        job_tracker.update(job_id, "building_prompt")
        prompt = build_prompt(
            framework      = payload["framework"],
            cloud_provider = payload["cloud_provider"],
            control_id     = payload["control_id"],
            domain         = payload["domain"],
            description    = payload["description"],
            extra_context  = payload.get("extra_context",""),
            service_type   = payload.get("service_type",""),
        )
        job_tracker.update(job_id, "calling_groq")
        script_text, model = generate_audit_script(prompt)
        job_tracker.update(job_id, "script_generated", {"model": model})

        if not run_script:
            job_tracker.finish(job_id, {"script": script_text, "model": model})
            return

        job_tracker.update(job_id, "running_script")
        result = save_and_run_script(
            script_text    = script_text,
            control_id     = payload["control_id"],
            cloud_provider = payload["cloud_provider"],
        )
        if not result["success"]:
            job_tracker.fail(job_id, result["error"]); return

        evidence = result.get("evidence", [])
        job_tracker.update(job_id, "script_complete", {"records": len(evidence)})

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

        job_tracker.update(job_id, "generating_report")
        report = compile_report(
            evidence         = evidence,
            control_name     = f"{payload['control_id']} — {payload['domain']}",
            cloud_provider   = payload["cloud_provider"],
            framework        = payload["framework"],
            control_id       = payload["control_id"],
            service_type     = payload.get("service_type", payload["domain"]),
            screenshot_paths = screenshot_paths,
        )
        job_tracker.finish(job_id, {
            "script_path"      : result["script_path"],
            "evidence_records" : len(evidence),
            "screenshot_count" : len(screenshot_paths),
            "excel_path"       : report.get("excel",""),
            "pdf_path"         : report.get("pdf",""),
        })
    except Exception as exc:
        log.exception("Pipeline error for job %s", job_id)
        job_tracker.fail(job_id, str(exc))


@api.route("/audit/run", methods=["POST"])
@require_role("admin", "auditor")
def audit_run():
    """
    POST /api/audit/run
    ────────────────────
    Role  : admin | auditor
    Body  : {
        "framework"       : "SOC2",
        "cloud_provider"  : "Azure",
        "control_id"      : "CC6.1",
        "domain"          : "Encryption",
        "description"     : "Key Vault keys must have rotation enabled.",
        "service_type"    : "Key Vault",   (optional)
        "extra_context"   : "...",         (optional)
        "take_screenshots": true           (optional, default true)
    }
    202   : { "job_id": "a3f7b2c1", "status": "started",
              "poll_url": "/api/jobs/a3f7b2c1" }
    400   : { "error": "..." }
    """
    data = request.get_json(silent=True) or {}
    err  = _validate_run_body(data)
    if err: return jsonify({"error": err}), 400

    job_id     = job_tracker.create(payload=data)
    take_shots = bool(data.get("take_screenshots", True))

    threading.Thread(
        target  = _run_pipeline,
        args    = (job_id, data, True, take_shots),
        daemon  = True,
        name    = f"audit-{job_id}",
    ).start()

    return jsonify({
        "job_id"  : job_id,
        "status"  : "started",
        "poll_url": f"/api/jobs/{job_id}",
    }), 202


@api.route("/audit/generate", methods=["POST"])
@require_role("admin", "auditor")
def audit_generate():
    """
    POST /api/audit/generate
    ─────────────────────────
    Generates a Python audit script via Groq. Does NOT execute it.
    Synchronous — returns when Groq responds (typically 5–15 s).

    Body  : same as /audit/run
    200   : { "script": "import sys...", "model": "llama-3.3-70b-versatile",
              "prompt_length": 1234 }
    400   : { "error": "..." }
    500   : { "error": "Groq error message" }
    """
    data = request.get_json(silent=True) or {}
    err  = _validate_run_body(data)
    if err: return jsonify({"error": err}), 400
    try:
        prompt = build_prompt(
            framework      = data["framework"],
            cloud_provider = data["cloud_provider"],
            control_id     = data["control_id"],
            domain         = data["domain"],
            description    = data["description"],
            extra_context  = data.get("extra_context",""),
            service_type   = data.get("service_type",""),
        )
        script, model = generate_audit_script(prompt)
        return jsonify({"script": script, "model": model, "prompt_length": len(prompt)})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@api.route("/audit/execute", methods=["POST"])
@require_role("admin", "auditor")
def audit_execute():
    """
    POST /api/audit/execute
    ────────────────────────
    Execute a previously saved script by filename (from Downloads folder).

    Body  : { "script_filename": "audit_CC6.1_20250529_120000.py" }
    202   : { "job_id": "...", "poll_url": "..." }
    400   : { "error": "script_filename required" }
    404   : { "error": "Script not found" }
    """
    from config import SCRIPTS_FOLDER
    data     = request.get_json(silent=True) or {}
    filename = data.get("script_filename","").strip()
    if not filename:
        return jsonify({"error": "script_filename is required"}), 400
    path = os.path.join(SCRIPTS_FOLDER, filename)
    if not os.path.isfile(path):
        return jsonify({"error": f"Script not found: {filename}"}), 404

    job_id = job_tracker.create(payload={"script_filename": filename})

    def _run():
        try:
            job_tracker.update(job_id, "running_script")
            result = save_and_run_script(script_path=path)
            if result["success"]:
                job_tracker.finish(job_id, {"records": len(result.get("evidence",[]))})
            else:
                job_tracker.fail(job_id, result["error"])
        except Exception as exc:
            job_tracker.fail(job_id, str(exc))

    threading.Thread(target=_run, daemon=True, name=f"exec-{job_id}").start()
    return jsonify({"job_id": job_id, "poll_url": f"/api/jobs/{job_id}"}), 202


@api.route("/audit/batch", methods=["POST"])
@require_role("admin", "auditor")
def audit_batch():
    """
    POST /api/audit/batch
    ──────────────────────
    Queue multiple saved control profiles for sequential execution.

    Body  : { "control_ids": ["<uuid1>", "<uuid2>", ...] }
    202   : { "jobs": [ {"control_uuid":"...","job_id":"..."}, ... ] }
    400   : { "error": "control_ids list is required" }
    """
    data = request.get_json(silent=True) or {}
    ids  = data.get("control_ids", [])
    if not ids:
        return jsonify({"error": "control_ids list is required"}), 400

    store = _load_controls()
    jobs  = []
    for uid in ids:
        rec = store.get(uid)
        if not rec:
            jobs.append({"control_uuid": uid, "error": "not found"})
            continue
        job_id = job_tracker.create(payload=rec)
        jobs.append({"control_uuid": uid, "job_id": job_id,
                     "poll_url": f"/api/jobs/{job_id}"})
        threading.Thread(
            target=_run_pipeline, args=(job_id, rec, True, True),
            daemon=True, name=f"batch-{job_id}"
        ).start()

    return jsonify({"jobs": jobs}), 202


# ═══════════════════════════════════════════════════════════════════
# JOB STATUS   /api/jobs/*   (any authenticated user)
# ═══════════════════════════════════════════════════════════════════

@api.route("/jobs", methods=["GET"])
@jwt_required()
def list_jobs():
    """
    GET /api/jobs
    ─────────────
    Role  : any authenticated
    Query : ?status=running|done|failed
    200   : { "jobs": [...], "count": N }

    Each job object:
        { job_id, status, stage, created_at, updated_at,
          result?, error?, history: [{stage, at, meta?}] }
    """
    status_filter = request.args.get("status","").lower()
    jobs = job_tracker.all()
    if status_filter:
        jobs = [j for j in jobs if j.get("status") == status_filter]
    return jsonify({"jobs": jobs, "count": len(jobs)})


@api.route("/jobs/<string:job_id>", methods=["GET"])
@jwt_required()
def get_job(job_id):
    """
    GET /api/jobs/<job_id>
    ───────────────────────
    Role  : any authenticated
    200   : full job object (see /api/jobs for shape)
    404   : { "error": "Job not found" }

    Pipeline stages in order:
        queued → building_prompt → calling_groq → script_generated →
        running_script → script_complete → capturing_screenshots →
        generating_report → done | failed
    """
    job = job_tracker.get(job_id)
    if not job:
        return jsonify({"error": f"Job '{job_id}' not found"}), 404
    return jsonify(job)


@api.route("/jobs/<string:job_id>", methods=["DELETE"])
@jwt_required()
def clear_job(job_id):
    """
    DELETE /api/jobs/<job_id>
    ──────────────────────────
    Removes a completed or failed job from the tracker.
    200 : { "cleared": "<job_id>" }
    404 : { "error": "..." }
    """
    if not job_tracker.remove(job_id):
        return jsonify({"error": "Job not found"}), 404
    return jsonify({"cleared": job_id})


# ═══════════════════════════════════════════════════════════════════
# REPORTS   /api/reports/*   (any authenticated user)
# ═══════════════════════════════════════════════════════════════════

import glob as _glob
from datetime import datetime as _dt
from flask import send_from_directory, abort as _abort
from config import OUTPUT_FOLDER, SCREENSHOTS_DIR


def _file_meta(path):
    s = os.stat(path)
    return {
        "filename"   : os.path.basename(path),
        "size_bytes" : s.st_size,
        "size_kb"    : round(s.st_size / 1024, 1),
        "modified_at": _dt.fromtimestamp(s.st_mtime).isoformat(),
        "type"       : os.path.splitext(path)[1].lstrip(".").upper(),
    }


@api.route("/reports", methods=["GET"])
@jwt_required()
def list_reports():
    """
    GET /api/reports
    ─────────────────
    Role  : any authenticated
    Query : ?type=xlsx|pdf  (filter by file type)
    200   : { "reports": [...], "count": N, "folder": "..." }

    Each item: { filename, size_bytes, size_kb, modified_at, type }
    """
    os.makedirs(OUTPUT_FOLDER, exist_ok=True)
    type_filter = request.args.get("type","").lower()
    exts = {"xlsx": ["*.xlsx"], "pdf": ["*.pdf"]}.get(type_filter, ["*.xlsx","*.pdf"])
    files = []
    for ext in exts:
        for p in sorted(_glob.glob(os.path.join(OUTPUT_FOLDER, ext)),
                        key=os.path.getmtime, reverse=True):
            files.append(_file_meta(p))
    return jsonify({"reports": files, "count": len(files), "folder": OUTPUT_FOLDER})


@api.route("/reports/summary", methods=["GET"])
@jwt_required()
def reports_summary():
    """
    GET /api/reports/summary
    ─────────────────────────
    200 : { excel_count, pdf_count, screenshot_count,
            latest_excel, latest_pdf, output_folder }
    """
    os.makedirs(OUTPUT_FOLDER,   exist_ok=True)
    os.makedirs(SCREENSHOTS_DIR, exist_ok=True)
    xlsx = _glob.glob(os.path.join(OUTPUT_FOLDER,   "*.xlsx"))
    pdfs = _glob.glob(os.path.join(OUTPUT_FOLDER,   "*.pdf"))
    pngs = _glob.glob(os.path.join(SCREENSHOTS_DIR, "*.png"))
    return jsonify({
        "excel_count"      : len(xlsx),
        "pdf_count"        : len(pdfs),
        "screenshot_count" : len(pngs),
        "latest_excel"     : os.path.basename(max(xlsx, key=os.path.getmtime)) if xlsx else None,
        "latest_pdf"       : os.path.basename(max(pdfs, key=os.path.getmtime)) if pdfs else None,
        "output_folder"    : OUTPUT_FOLDER,
    })


@api.route("/reports/download/<path:filename>", methods=["GET"])
@jwt_required()
def download_report(filename):
    """
    GET /api/reports/download/<filename>
    ─────────────────────────────────────
    Streams the file as a download attachment.
    404 if file does not exist.
    """
    safe = os.path.basename(filename)
    if not os.path.isfile(os.path.join(OUTPUT_FOLDER, safe)):
        return jsonify({"error": "File not found"}), 404
    return send_from_directory(OUTPUT_FOLDER, safe, as_attachment=True)


@api.route("/reports/<path:filename>", methods=["DELETE"])
@require_role("admin", "auditor")
def delete_report(filename):
    """
    DELETE /api/reports/<filename>
    ───────────────────────────────
    Role  : admin | auditor
    200   : { "deleted": "<filename>" }
    404   : { "error": "..." }
    """
    safe = os.path.basename(filename)
    path = os.path.join(OUTPUT_FOLDER, safe)
    if not os.path.isfile(path):
        return jsonify({"error": "File not found"}), 404
    os.remove(path)
    return jsonify({"deleted": safe})


@api.route("/reports/screenshots", methods=["GET"])
@jwt_required()
def list_screenshots():
    """
    GET /api/reports/screenshots
    ─────────────────────────────
    200 : { "screenshots": [...], "count": N }
    """
    os.makedirs(SCREENSHOTS_DIR, exist_ok=True)
    files = [_file_meta(p) for p in sorted(
        _glob.glob(os.path.join(SCREENSHOTS_DIR, "*.png")),
        key=os.path.getmtime, reverse=True
    )]
    return jsonify({"screenshots": files, "count": len(files)})


# ═══════════════════════════════════════════════════════════════════
# META   /api/meta/*   (any authenticated user)
# ═══════════════════════════════════════════════════════════════════

from config import SUPPORTED_FRAMEWORKS, SUPPORTED_CLOUDS


@api.route("/meta/frameworks", methods=["GET"])
@jwt_required()
def meta_frameworks():
    """
    GET /api/meta/frameworks
    200 : { "frameworks": ["SOC2","ISO27001",...] }
    """
    return jsonify({"frameworks": SUPPORTED_FRAMEWORKS})


@api.route("/meta/clouds", methods=["GET"])
@jwt_required()
def meta_clouds():
    """
    GET /api/meta/clouds
    200 : { "clouds": ["Azure","AWS","GCP"] }
    """
    return jsonify({"clouds": SUPPORTED_CLOUDS})


@api.route("/meta/domains", methods=["GET"])
@jwt_required()
def meta_domains():
    """
    GET /api/meta/domains
    20  : { "domains": [...] }
    """
    domains = [
        "Access Control", "Encryption", "Logging & Monitoring",
        "Network Security", "Data Protection", "Identity",
        "Vulnerability Mgmt", "Incident Response",
    ]
    return jsonify({"domains": domains})


@api.route("/meta/pipeline-stages", methods=["GET"])
@jwt_required()
def meta_pipeline_stages():
    """
    GET /api/meta/pipeline-stages
    Returns the ordered list of pipeline stage keys the Angular
    frontend should use when rendering the progress tracker.
    200 : { "stages": ["queued","building_prompt",...,"done"] }
    """
    stages = [
        "queued", "building_prompt", "calling_groq", "script_generated",
        "running_script", "script_complete", "capturing_screenshots",
        "generating_report", "done",
    ]
    return jsonify({"stages": stages, "terminal_states": ["done", "failed"]})


# ═══════════════════════════════════════════════════════════════════
# HEALTH   /api/health   (public — no auth needed)
# ═══════════════════════════════════════════════════════════════════

@api.route("/health", methods=["GET"])
def health():
    """
    GET /api/health
    ───────────────
    Public — no token required.
    200 : { "status": "ok", "service": "AuditBot" }
    """
    return jsonify({"status": "ok", "service": "AuditBot"})
