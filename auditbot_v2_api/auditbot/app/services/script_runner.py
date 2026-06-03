"""
app/services/script_runner.py — Script Validation & Execution Service

Wraps script_validator.py (core) + subprocess execution.
Returns structured result dict so callers don't need to parse stdout.
"""

import os
import sys
import json
import subprocess
import logging
import datetime
from config import SCRIPTS_FOLDER, LOGS_FOLDER

log = logging.getLogger(__name__)

AUDITBOT_PATH = r"C:\AuditBot"
TIMEOUT_SECS  = 300     # 5 minutes max per script


def save_and_run_script(
    script_text    : str  = "",
    script_path    : str  = "",
    control_id     : str  = "audit",
    cloud_provider : str  = "",
) -> dict:
    """
    1. If script_text given → save to SCRIPTS_FOLDER.
    2. Validate + auto-fix via script_validator.
    3. Execute via subprocess.
    4. Parse stdout for evidence JSON if present.
    Returns:
        {
            "success"     : bool,
            "script_path" : str,
            "stdout"      : str,
            "stderr"      : str,
            "evidence"    : list[dict],   # parsed if script emits JSON
            "error"       : str,          # on failure
        }
    """
    # ── Step 1: Save script text if provided ──────────────────────
    if script_text and not script_path:
        os.makedirs(SCRIPTS_FOLDER, exist_ok=True)
        ts       = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_cid = control_id.replace("/", "-").replace(" ", "_")
        filename = f"audit_{safe_cid}_{ts}.py"
        script_path = os.path.join(SCRIPTS_FOLDER, filename)
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(script_text)
        log.info("Script saved: %s", script_path)

    if not script_path or not os.path.isfile(script_path):
        return {"success": False, "error": f"Script file not found: {script_path}",
                "evidence": [], "stdout": "", "stderr": "", "script_path": script_path}

    # ── Step 2: Validate + auto-fix ──────────────────────────────
    _run_validator(script_path)

    # ── Step 3: Execute ───────────────────────────────────────────
    log.info("Executing: %s", os.path.basename(script_path))
    try:
        result = subprocess.run(
            [sys.executable, script_path],
            capture_output = True,
            text           = True,
            timeout        = TIMEOUT_SECS,
            env            = {**os.environ, "PYTHONPATH": AUDITBOT_PATH},
        )
    except subprocess.TimeoutExpired:
        return {"success": False, "error": f"Script timed out after {TIMEOUT_SECS}s",
                "evidence": [], "stdout": "", "stderr": "", "script_path": script_path}
    except Exception as exc:
        return {"success": False, "error": str(exc),
                "evidence": [], "stdout": "", "stderr": "", "script_path": script_path}

    stdout = result.stdout or ""
    stderr = result.stderr or ""

    # ── Step 4: Log output ───────────────────────────────────────
    _write_run_log(script_path, stdout, stderr, result.returncode)

    if result.returncode != 0:
        log.error("Script failed (rc=%d): %s", result.returncode, stderr[:300])
        return {
            "success"    : False,
            "error"      : stderr[:500] or "Script exited with non-zero return code",
            "stdout"     : stdout,
            "stderr"     : stderr,
            "evidence"   : [],
            "script_path": script_path,
        }

    # ── Step 5: Extract evidence from stdout (if script emitted JSON) ──
    evidence = _parse_evidence_from_output(stdout)

    log.info("Script completed OK. Evidence records: %d", len(evidence))
    return {
        "success"    : True,
        "script_path": script_path,
        "stdout"     : stdout,
        "stderr"     : stderr,
        "evidence"   : evidence,
    }


# ── Internal helpers ────────────────────────────────────────────────────────

def _run_validator(script_path: str):
    """Call script_validator.run() from core/. Silently skip if unavailable."""
    try:
        if AUDITBOT_PATH not in sys.path:
            sys.path.insert(0, AUDITBOT_PATH)
        from script_validator import run as validate_run
        validate_run(script_path)
    except ImportError:
        log.debug("script_validator not found — skipping validation")
    except Exception as exc:
        log.warning("Validator warning: %s", exc)


def _parse_evidence_from_output(stdout: str) -> list:
    """
    Scripts can emit evidence JSON between markers:
        ##EVIDENCE_START##
        [ { ... }, ... ]
        ##EVIDENCE_END##
    If absent, returns empty list.
    """
    try:
        start = stdout.find("##EVIDENCE_START##")
        end   = stdout.find("##EVIDENCE_END##")
        if start != -1 and end != -1:
            raw = stdout[start + len("##EVIDENCE_START##"):end].strip()
            return json.loads(raw)
    except Exception as exc:
        log.debug("Evidence JSON parse failed: %s", exc)
    return []


def _write_run_log(script_path: str, stdout: str, stderr: str, returncode: int):
    os.makedirs(LOGS_FOLDER, exist_ok=True)
    log_file = os.path.join(LOGS_FOLDER, "script_runs.log")
    ts       = datetime.datetime.now().isoformat()
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(f"\n{'='*60}\n")
        f.write(f"[{ts}] {os.path.basename(script_path)} | rc={returncode}\n")
        if stdout:
            f.write(f"STDOUT:\n{stdout[:2000]}\n")
        if stderr:
            f.write(f"STDERR:\n{stderr[:1000]}\n")
