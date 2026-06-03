"""
app/routes/status.py — Job Status Routes

GET  /api/status/<job_id>   → poll a specific job
GET  /api/status            → list all active/recent jobs
DELETE /api/status/<job_id> → clear a completed/failed job
"""

import logging
from flask import Blueprint, jsonify
from app.utils.job_tracker import job_tracker

status_bp = Blueprint("status", __name__)
log = logging.getLogger(__name__)


@status_bp.route("/<string:job_id>", methods=["GET"])
def get_status(job_id: str):
    job = job_tracker.get(job_id)
    if not job:
        return jsonify({"error": f"Job {job_id} not found"}), 404
    return jsonify(job)


@status_bp.route("", methods=["GET"])
def list_jobs():
    jobs = job_tracker.all()
    return jsonify({
        "jobs"  : jobs,
        "count" : len(jobs),
    })


@status_bp.route("/<string:job_id>", methods=["DELETE"])
def clear_job(job_id: str):
    removed = job_tracker.remove(job_id)
    if not removed:
        return jsonify({"error": "Job not found"}), 404
    return jsonify({"cleared": job_id})
