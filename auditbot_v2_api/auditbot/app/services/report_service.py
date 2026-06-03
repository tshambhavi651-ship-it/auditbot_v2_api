"""
app/services/report_service.py — Report Generation Service

Thin wrapper around:
    core/report_generator.py   → Excel + PDF evidence reports
    core/tod_toe_generator.py  → TOD / TOE audit sheets (appended to same Excel)
"""

import os
import sys
import logging
from config import OUTPUT_FOLDER, AUDITOR_NAME

AUDITBOT_PATH = r"C:\AuditBot"
log = logging.getLogger(__name__)


def compile_report(
    evidence         : list,
    control_name     : str,
    cloud_provider   : str  = "",
    framework        : str  = "",
    control_id       : str  = "",
    service_type     : str  = "",
    screenshot_paths : list = None,
) -> dict:
    """
    1. Generate Excel + PDF via report_generator.generate_both_reports().
    2. Append TOD/TOE sheets via tod_toe_generator.append_tod_toe().
    Returns { "excel": path, "pdf": path } — values are "" on failure.
    """
    os.makedirs(OUTPUT_FOLDER, exist_ok=True)
    screenshot_paths = screenshot_paths or []

    if not evidence:
        log.warning("compile_report called with empty evidence list")
        return {"excel": "", "pdf": ""}

    # ── Step 1: Core Excel + PDF ──────────────────────────────────
    excel_path, pdf_path = _generate_base_reports(evidence, control_name)

    # ── Step 2: TOD / TOE sheets ──────────────────────────────────
    if excel_path and cloud_provider and control_id:
        _append_tod_toe(
            excel_path     = excel_path,
            cloud_provider = cloud_provider,
            service_type   = service_type or control_name,
            framework      = framework,
            control_id     = control_id,
        )

    return {"excel": excel_path, "pdf": pdf_path}


def _generate_base_reports(evidence: list, control_name: str) -> tuple[str, str]:
    """Call report_generator from C:\\AuditBot or local core/."""
    try:
        _inject_path()
        from report_generator import generate_both_reports
        excel, pdf = generate_both_reports(evidence, control_name)
        log.info("Reports generated: %s | %s", excel, pdf)
        return excel or "", pdf or ""
    except ImportError:
        log.warning("report_generator not found — trying local fallback")
        return _fallback_excel(evidence, control_name), ""
    except Exception as exc:
        log.error("Report generation error: %s", exc)
        return "", ""


def _append_tod_toe(
    excel_path    : str,
    cloud_provider: str,
    service_type  : str,
    framework     : str,
    control_id    : str,
):
    """Append Test of Design + Test of Effectiveness sheets to existing Excel."""
    try:
        _inject_path()
        from tod_toe_generator import append_tod_toe
        append_tod_toe(
            excel_path     = excel_path,
            cloud          = cloud_provider,
            service_type   = service_type,
            framework      = framework,
            control_id     = control_id,
            auditor        = AUDITOR_NAME,
        )
        log.info("TOD/TOE appended to %s", excel_path)
    except ImportError:
        log.debug("tod_toe_generator not available — skipping TOD/TOE")
    except Exception as exc:
        log.warning("TOD/TOE error: %s", exc)


def _inject_path():
    if AUDITBOT_PATH not in sys.path:
        sys.path.insert(0, AUDITBOT_PATH)


def _fallback_excel(evidence: list, control_name: str) -> str:
    """
    Minimal Excel fallback using openpyxl when report_generator is unavailable.
    Writes a basic sheet so the pipeline never silently drops evidence.
    """
    import datetime
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment

        ts       = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe     = control_name.replace(" ", "_").replace("/", "-")
        filename = f"Evidence_{safe}_{ts}.xlsx"
        filepath = os.path.join(OUTPUT_FOLDER, filename)

        wb = Workbook()
        ws = wb.active
        ws.title = "Evidence"

        if evidence:
            headers = list(evidence[0].keys())
            hdr_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
            hdr_font = Font(color="FFFFFF", bold=True)

            for ci, h in enumerate(headers, 1):
                cell = ws.cell(row=1, column=ci, value=h)
                cell.fill      = hdr_fill
                cell.font      = hdr_font
                cell.alignment = Alignment(horizontal="center")

            for ri, row in enumerate(evidence, 2):
                for ci, key in enumerate(headers, 1):
                    ws.cell(row=ri, column=ci, value=str(row.get(key, "")))

        wb.save(filepath)
        log.info("Fallback Excel saved: %s", filepath)
        return filepath
    except Exception as exc:
        log.error("Fallback Excel failed: %s", exc)
        return ""
