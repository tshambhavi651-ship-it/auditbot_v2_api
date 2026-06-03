"""
app/routes/reports.py — Report Management Routes

GET  /api/reports              → list all output files
GET  /api/reports/download/<filename>  → download a file
DELETE /api/reports/<filename> → delete a report file
GET  /api/reports/screenshots  → list screenshot files
"""

import os
import glob
import logging
from datetime import datetime
from flask import Blueprint, jsonify, send_from_directory, abort
from config import OUTPUT_FOLDER, SCREENSHOTS_DIR

reports_bp = Blueprint("reports", __name__)
log = logging.getLogger(__name__)


def _file_info(path: str) -> dict:
    stat = os.stat(path)
    return {
        "filename"    : os.path.basename(path),
        "size_bytes"  : stat.st_size,
        "size_kb"     : round(stat.st_size / 1024, 1),
        "modified_at" : datetime.fromtimestamp(stat.st_mtime).isoformat(),
        "type"        : os.path.splitext(path)[1].lstrip(".").upper(),
    }


@reports_bp.route("", methods=["GET"])
def list_reports():
    """Return all Excel and PDF files in the output folder."""
    os.makedirs(OUTPUT_FOLDER, exist_ok=True)
    files = []
    for ext in ("*.xlsx", "*.pdf"):
        for path in sorted(glob.glob(os.path.join(OUTPUT_FOLDER, ext)),
                           key=os.path.getmtime, reverse=True):
            files.append(_file_info(path))
    return jsonify({"reports": files, "count": len(files), "folder": OUTPUT_FOLDER})


@reports_bp.route("/download/<path:filename>", methods=["GET"])
def download_report(filename: str):
    """Serve a report file for download."""
    safe = os.path.basename(filename)   # strip any path traversal
    if not os.path.isfile(os.path.join(OUTPUT_FOLDER, safe)):
        abort(404)
    return send_from_directory(OUTPUT_FOLDER, safe, as_attachment=True)


@reports_bp.route("/<path:filename>", methods=["DELETE"])
def delete_report(filename: str):
    safe = os.path.basename(filename)
    path = os.path.join(OUTPUT_FOLDER, safe)
    if not os.path.isfile(path):
        return jsonify({"error": "File not found"}), 404
    os.remove(path)
    log.info("Deleted report: %s", safe)
    return jsonify({"deleted": safe})


@reports_bp.route("/screenshots", methods=["GET"])
def list_screenshots():
    """Return all screenshot PNG files."""
    os.makedirs(SCREENSHOTS_DIR, exist_ok=True)
    files = []
    for path in sorted(glob.glob(os.path.join(SCREENSHOTS_DIR, "*.png")),
                       key=os.path.getmtime, reverse=True):
        files.append(_file_info(path))
    return jsonify({"screenshots": files, "count": len(files), "folder": SCREENSHOTS_DIR})


@reports_bp.route("/screenshots/download/<path:filename>", methods=["GET"])
def download_screenshot(filename: str):
    safe = os.path.basename(filename)
    if not os.path.isfile(os.path.join(SCREENSHOTS_DIR, safe)):
        abort(404)
    return send_from_directory(SCREENSHOTS_DIR, safe, as_attachment=False)


@reports_bp.route("/summary", methods=["GET"])
def summary():
    """Quick stats: count of reports, screenshots, latest file."""
    os.makedirs(OUTPUT_FOLDER,   exist_ok=True)
    os.makedirs(SCREENSHOTS_DIR, exist_ok=True)

    xlsx = glob.glob(os.path.join(OUTPUT_FOLDER, "*.xlsx"))
    pdfs = glob.glob(os.path.join(OUTPUT_FOLDER, "*.pdf"))
    pngs = glob.glob(os.path.join(SCREENSHOTS_DIR, "*.png"))

    latest_excel = max(xlsx, key=os.path.getmtime, default=None)
    latest_pdf   = max(pdfs, key=os.path.getmtime, default=None)

    return jsonify({
        "excel_count"       : len(xlsx),
        "pdf_count"         : len(pdfs),
        "screenshot_count"  : len(pngs),
        "latest_excel"      : os.path.basename(latest_excel) if latest_excel else None,
        "latest_pdf"        : os.path.basename(latest_pdf)   if latest_pdf   else None,
        "output_folder"     : OUTPUT_FOLDER,
        "screenshots_folder": SCREENSHOTS_DIR,
    })
